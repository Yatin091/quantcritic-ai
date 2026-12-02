import copy
import json
from pathlib import Path
from collections import Counter
import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient
from app import agent, research_v4
from app.schemas import (
    Strategy,
    Settings,
    Candle,
    BacktestRequest,
    ConditionGroup,
    Indicator,
)
from app.indicators import features
from app.backtester import run, evaluate
from app.market_data import demo
from app.multitimeframe import Timeline
from app.main import app

ROOT = Path(__file__).resolve().parents[1]
NO_COST = Settings(fee_bps=0, slippage_bps=0)


def cond(left, op, right):
    return {"left": left, "operator": op, "right": right}


def group(*conditions, mode="all"):
    return {"mode": mode, "conditions": list(conditions)}


def base(**kwargs):
    return Strategy.model_validate(
        {
            "name": "fixture",
            "market": {"symbol": "BTCUSDT", "timeframe": "15m"},
            "entry": group(cond("close", "greater_than", 0)),
            **kwargs,
        }
    )


def candle(i, o, h, l, c, volume=1):
    return Candle(timestamp=i * 900000, open=o, high=h, low=l, close=c, volume=volume)


def frame(candles):
    return pd.DataFrame([c.model_dump() for c in candles])


def test_bollinger_population_std_and_warmup():
    bars = [candle(i, v, v + 1, v - 1, v) for i, v in enumerate([10, 11, 12, 13])]
    f = features(
        frame(bars),
        base(
            indicators=[
                {"id": "bb", "type": "BOLLINGER_BANDS", "period": 3, "stddev": 2}
            ]
        ),
    )
    assert np.isnan(f["bb.lower"][:2]).all()
    assert f["bb"][2] == 11
    assert f["bb.upper"][2] == pytest.approx(11 + 2 * np.sqrt(2 / 3))
    assert f["bb.lower"][2] == pytest.approx(11 - 2 * np.sqrt(2 / 3))


def test_donchian_prior_channel_breakout():
    bars = [candle(i, v, v + 1, v - 1, v) for i, v in enumerate([10, 11, 12, 15])]
    f = features(
        frame(bars), base(indicators=[{"id": "dc", "type": "DONCHIAN", "period": 3}])
    )
    assert f["dc.upper"][2] == 13 and f["dc.lower"][2] == 9 and f["dc"][2] == 11
    assert (
        evaluate(
            ConditionGroup.model_validate(
                group(cond("close", "greater_than", "dc.upper[1]"))
            ),
            f,
            3,
        )
        is True
    )


def test_vwap_utc_reset_and_zero_volume():
    bars = [
        candle(0, 10, 10, 10, 10, 0),
        candle(1, 10, 10, 10, 10, 2),
        candle(2, 16, 16, 16, 16, 1),
        candle(96, 30, 30, 30, 30, 5),
    ]
    f = features(frame(bars), base(indicators=[{"id": "v", "type": "VWAP"}]))
    assert np.isnan(f["v"][0])
    assert f["v"][1:] == pytest.approx([10, 12, 30])
    f = features(frame(bars[1:]), base(indicators=[{"id": "v", "type": "VWAP"}]))
    assert np.isnan(f["v"][:2]).all() and f["v"][2] == 30


def test_supertrend_hand_checked_flip():
    bars = [candle(i, v, v + 1, v - 1, v) for i, v in enumerate([10, 10, 20, 22, 5])]
    f = features(
        frame(bars),
        base(
            indicators=[
                {"id": "st", "type": "SUPERTREND", "period": 2, "multiplier": 1}
            ]
        ),
    )
    assert np.isnan(f["st"][0])
    assert f["st"][1] == 12
    assert f["st.direction"][1:] == pytest.approx([-1, 1, 1, -1])
    assert f["st"][2] == pytest.approx(13.5)


def test_stoch_rsi_range_and_components():
    bars = demo(base().market, 300)
    f = features(
        frame(bars),
        base(
            indicators=[
                {
                    "id": "sr",
                    "type": "STOCH_RSI",
                    "period": 5,
                    "stochastic_period": 5,
                    "smooth_k": 2,
                    "smooth_d": 3,
                }
            ]
        ),
    )
    k = f["sr.k"]
    d = f["sr.d"]
    assert np.isnan(k[:9]).all()
    assert np.array_equal(f["sr"], k, equal_nan=True)
    assert 0 <= np.nanmin(k) <= np.nanmax(k) <= 100 + 1e-10
    assert np.allclose(d, pd.Series(k).rolling(3).mean(), equal_nan=True)


@pytest.mark.parametrize(
    "type,keys",
    [
        ("BOLLINGER_BANDS", ["", "upper", "lower"]),
        ("DONCHIAN", ["", "upper", "lower"]),
        ("SUPERTREND", ["", "direction"]),
        ("VWAP", [""]),
        ("STOCH_RSI", ["", "k", "d"]),
    ],
)
def test_indicator_prefix_invariance(type, keys):
    bars = demo(base().market, 250)
    s = base(indicators=[{"id": "a", "type": type, "period": 5}])
    f = features(frame(bars), s)
    g = features(frame(bars[:120]), s)
    for key in keys:
        name = "a" + ("." + key if key else "")
        assert np.allclose(f[name][:120], g[name], equal_nan=True)


@pytest.mark.parametrize(
    "bad",
    [
        "close[-1]",
        "close[501]",
        "close[1.5]",
        "close[01]",
        "close+1",
        "future",
        "bb.unknown[1]",
    ],
)
def test_bad_operand_rejected(bad):
    with pytest.raises(ValueError):
        base(
            entry=group(cond(bad, "greater_than", 0)),
            indicators=[{"id": "bb", "type": "BOLLINGER_BANDS"}],
        )


def test_nested_boolean_lags_and_crosses():
    f = {"close": [1.0, 2.0, 3.0], "open": [2.0, 1.0, 2.0]}
    g = ConditionGroup.model_validate(
        group(
            group(cond("close[1]", "greater_than", "open[1]"), mode="not"),
            cond("close", "crosses_above", 2),
            mode="any",
        )
    )
    assert evaluate(g, f, 0) is None
    assert evaluate(g, f, 1) is True
    assert evaluate(g, f, 2) is True
    g = ConditionGroup.model_validate(group(cond("close[1]", "crosses_above", 1)))
    assert evaluate(g, f, 1) is None and evaluate(g, f, 2) is True


def dual(long=None, short=None, **kw):
    return base(
        direction="both",
        entry=None,
        entries={
            "long": long or group(cond("close", "greater_than", "open")),
            "short": short or group(cond("close", "less_than", "open")),
        },
        **kw,
    )


def test_directional_orders_and_stop_target():
    s = dual(
        risk={
            "stop_loss": {"type": "percent", "value": 1},
            "take_profit": {"type": "risk_reward", "value": 2},
        }
    )
    bars = [
        candle(0, 99, 100, 99, 100),
        candle(1, 100, 102.1, 99.5, 99.8),
        candle(2, 100, 100.5, 97.9, 99.9),
    ]
    t = run(s, bars, NO_COST)["trades"]
    assert [x["direction"] for x in t] == ["long", "short"]
    assert [x["entry_bar"] for x in t] == [1, 2]
    assert [x["exit_reason"] for x in t] == ["target", "target"]
    assert [(x["stop"], x["target"]) for x in t] == [(99, 102), (101, 98)]
    assert all(x["net_pnl"] > 0 for x in t)


def test_conflicting_direction_skips():
    g = group(cond("close", "greater_than", 0))
    s = dual(g, g)
    r = run(s, [candle(i, 100, 101, 99, 100) for i in range(5)], NO_COST)
    assert not r["trades"] and r["conflicting_signals"] == 4


def test_both_rejects_common_entry_and_sequence():
    d = dual().model_dump()
    d["entry"] = group(cond("close", "greater_than", 0))
    with pytest.raises(ValueError):
        Strategy.model_validate(d)
    d = dual().model_dump()
    d["sequence"] = [{"id": "a", "event": "bos"}]
    with pytest.raises(ValueError):
        Strategy.model_validate(d)


def test_htf_outputs_close_aligned():
    s = base(
        indicators=[
            {"id": "bb", "type": "BOLLINGER_BANDS", "period": 2, "timeframe": "1h"}
        ]
    )
    bars = demo(s.market, 20)
    f = Timeline(s, bars).features(frame(bars))
    assert np.isnan(f["bb.upper"][:7]).all()
    expected = np.mean([bars[3].close, bars[7].close]) + 2 * np.std(
        [bars[3].close, bars[7].close]
    )
    assert f["bb.upper"][7:11] == pytest.approx([expected] * 4)


def test_shared_research_filter_preserves_both_sides():
    s = Strategy.model_validate(agent.BOLLINGER_EXAMPLE)
    for new in [
        agent.candidate(s),
        research_v4.build_variant(s, research_v4.offline_specs(s, 2)[1]),
    ]:
        assert (
            new.risk == s.risk
            and new.entries.long.conditions[0] == s.entries.long
            and new.entries.short.conditions[0] == s.entries.short
        )
        assert new.entry is None and new.direction == "both"


HINGLISH = "Bhai mujhe Bitcoin mein 15 minute ke chart par trading karni hai. Main Bollinger Bands use karta hu jiska period 20 aur standard deviation 2 hai. Jab market ki candle lower band ke neeche close ho aur uske immediately baad wali candle wapas lower band ke upar close ho jaye, tab agli candle opening par buying. Selling opposite upper band. Stop loss 0.8%, target 2.5R, account risk 1%, no leverage, one position."


def test_ai_assisted_prompt_schema_and_approval(monkeypatch, tmp_path):
    monkeypatch.setenv("QUANTCRITIC_MEMORY_DB", str(tmp_path / "kb.db"))
    calls = []

    def provider(prompt):
        calls.append(prompt)
        assert (
            "BOLLINGER_BANDS" in prompt and "Composable directional example" in prompt
        )
        assert "Hinglish" in prompt and HINGLISH in prompt
        return agent._draft_example(copy.deepcopy(agent.BOLLINGER_EXAMPLE))

    monkeypatch.setattr(agent, "ask_gemini", provider)
    c = TestClient(app)
    d = c.post("/api/strategy/parse", json={"text": HINGLISH}).json()
    assert (
        d["status"] == "draft"
        and d["intelligence"]["source"] == "gemini"
        and len(calls) == 1
    )
    s = d["strategy"]
    assert s["direction"] == "both" and s["risk"]["stop_loss"]["value"] == 0.8
    approved = c.post(
        "/api/intelligence/approve",
        json={"text": HINGLISH, "strategy": s, "learn": True, "confirmed": True},
    )
    assert approved.status_code == 200, approved.text
    assert (
        c.post("/api/strategy/parse", json={"text": HINGLISH}).json()["intelligence"][
            "source"
        ]
        == "approved_memory"
        and len(calls) == 1
    )
    result = c.post(
        "/api/backtest/visual",
        json={"strategy": s, "data": {"source": "demo", "count": 500}},
    )
    assert result.status_code == 200, result.text
    result = result.json()
    assert result["trade_evidence"]["continuous"] and len(
        result["trade_evidence"]["windows"]
    ) == len(result["trades"])


def test_bollinger_full_demo_against_independent_signal_checks():
    req = BacktestRequest.model_validate_json(
        (ROOT / "examples/bollinger_demo.json").read_text()
    )
    bars = demo(req.strategy.market, req.data.count)
    r = run(req.strategy, bars, req.settings)
    assert Counter(t["direction"] for t in r["trades"]) == {"long": 401, "short": 505}
    for t in r["trades"]:
        i = t["entry_bar"] - 1
        assert i >= 20
        assert t["entry_timestamp"] - t["signal_timestamp"] == 900000

        def band(j, side):
            prices = np.array([x.close for x in bars[j - 19 : j + 1]])
            return prices.mean() + side * 2 * prices.std(ddof=0)

        if t["direction"] == "long":
            assert bars[i - 1].close < band(i - 1, -1) and bars[i].close > band(i, -1)
            assert t["stop"] == pytest.approx(t["entry"] * 0.992) and t[
                "target"
            ] == pytest.approx(t["entry"] * 1.02)
        else:
            assert bars[i - 1].close > band(i - 1, 1) and bars[i].close < band(i, 1)
            assert t["stop"] == pytest.approx(t["entry"] * 1.008) and t[
                "target"
            ] == pytest.approx(t["entry"] * 0.98)
    assert sum(t["net_pnl"] for t in r["trades"]) == pytest.approx(
        r["final_capital"] - r["initial_capital"]
    )


def test_advanced_research_both_end_to_end():
    req = BacktestRequest.model_validate(
        {"strategy": agent.BOLLINGER_EXAMPLE, "data": {"source": "demo", "count": 900}}
    )
    result = research_v4.research_v4(
        req,
        options=research_v4.ResearchOptions(experiments=2, folds=2, simulations=100),
    )
    assert len(result["experiments"]) == 3
    assert all(
        x["strategy"]["direction"] == "both" and x["strategy"]["entries"]
        for x in result["experiments"]
    )
    assert len(result["walk_forward"]["folds"]) == 2
    json.dumps(result, allow_nan=False)
