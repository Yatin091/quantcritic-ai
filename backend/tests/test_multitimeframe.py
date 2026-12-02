import json
from pathlib import Path
import numpy as np
import pandas as pd
import pytest
from pydantic import ValidationError
from app.schemas import Strategy, Candle, Settings, BacktestRequest, DataRequest
from app.multitimeframe import aggregate, Timeline, MultiSequence, AdvancedStructure
from app.backtester import run
from app.market_data import demo
from app import agent

B = 300000


def c(i, o=100, h=102, l=98, close=101):
    return Candle(timestamp=i * B, open=o, high=h, low=l, close=close, volume=1)


def strat(**kw):
    return Strategy.model_validate(
        {
            "name": "MTF test",
            "market": {"timeframe": "5m"},
            "entry": {
                "conditions": [
                    {"left": "close", "operator": "greater_than", "right": 0}
                ]
            },
            **kw,
        }
    )


def vals(s, bars):
    return Timeline(s, bars).features(pd.DataFrame([x.model_dump() for x in bars]))


def test_aggregation_drops_partial_buckets():
    bars = [c(i, 100, 102 + i, 98 - i, 101) for i in range(1, 8)]
    a = aggregate(bars, B, 3 * B)
    assert (
        len(a) == 1
        and a[0].timestamp == 3 * B
        and a[0].high == 107
        and a[0].low == 93
        and a[0].volume == 3
    )


def test_sma_available_at_close_only():
    bars = [c(i, 100 + i, 102 + i, 98 + i, 101 + i) for i in range(9)]
    s = strat(
        indicators=[{"id": "htf", "type": "SMA", "period": 2, "timeframe": "15m"}]
    )
    a = vals(s, bars)["htf"]
    assert (
        np.isnan(a[:5]).all()
        and a[5] == 104.5
        and a[6] == 104.5
        and a[7] == 104.5
        and a[8] == 107.5
    )
    for n in range(2, len(bars) + 1):
        np.testing.assert_equal(vals(s, bars[:n])["htf"], a[:n])


def test_schema_rejects_lower_and_non_multiple():
    with pytest.raises(ValidationError):
        strat(indicators=[{"id": "x", "type": "EMA", "timeframe": "1m"}])
    with pytest.raises(ValidationError):
        Strategy.model_validate(
            {
                "name": "bad",
                "market": {"timeframe": "30m"},
                "sequence": [{"id": "x", "event": "fvg", "timeframe": "15m"}],
            }
        )


def test_fresh_event_and_distinct_close():
    s = strat(
        sequence=[
            {"id": "a", "event": "liquidity_sweep", "timeframe": "15m"},
            {"id": "b", "event": "fvg", "timeframe": "5m", "within_bars": 2},
        ]
    )
    m = MultiSequence(s)
    a = {("liquidity_sweep", "bullish"): {"low": 95, "high": 102, "level": 99}}
    b = {("fvg", "bullish"): {"zone": {"bottom": 99, "top": 100}}}
    assert m.advance(1, c(1), {"5m": (c(1), a)}) is None and m.index == 0
    assert (
        m.advance(2, c(2), {"15m": (c(0), a), "5m": (c(2), b)}) is None and m.index == 1
    )
    assert m.advance(3, c(3), {"15m": (c(0), b)}) is None and m.index == 1
    result = m.advance(4, c(4), {"5m": (c(4), b)})
    assert (
        result["a"]["close_timestamp"] == 3 * B
        and result["b"]["close_timestamp"] == 5 * B
    )


def test_expiry_uses_target_tf_closes():
    s = strat(
        sequence=[
            {"id": "a", "event": "fvg"},
            {"id": "b", "event": "bos", "timeframe": "15m", "within_bars": 1},
        ]
    )
    m = MultiSequence(s)
    a = {("fvg", "bullish"): {"zone": {"bottom": 99, "top": 100}}}
    m.advance(0, c(0), {"5m": (c(0), a)})
    for i in range(1, 5):
        m.advance(i, c(i), {})
        assert m.index == 1
    m.advance(5, c(5), {"15m": (c(3), {("bos", "bullish"): {"level": 101}})})
    assert m.index == 0


def test_actual_cross_tf_signal_next_open():
    # 15m FVG confirmed at 45m; next 5m retest occurs at 50m; entry at 50m.
    bars = (
        [c(i, 100, 101, 99, 100) for i in range(3)]
        + [c(i, 103, 104, 102, 103) for i in range(3, 6)]
        + [c(i, 106, 107, 105, 106) for i in range(6, 9)]
        + [
            c(9, 104, 108, 103, 107),
            c(10, 107, 108, 106, 107),
            c(11, 107, 108, 106, 107),
        ]
    )
    s = strat(
        sequence=[
            {"id": "gap", "event": "fvg", "timeframe": "15m"},
            {
                "id": "retest",
                "event": "zone_retest",
                "reference": "$gap.zone",
                "timeframe": "5m",
            },
        ]
    )
    r = run(s, bars, Settings(fee_bps=0, slippage_bps=0))
    t = r["trades"][0]
    assert (
        t["entry_bar"] == 10
        and t["events"]["gap"]["close_timestamp"] == 9 * B
        and t["events"]["retest"]["close_timestamp"] == 10 * B
    )
    assert t["signal_close_timestamp"] == t["entry_timestamp"]


def test_bias_blocks_setup():
    bars = [c(i) for i in range(15)]
    s = strat(
        indicators=[{"id": "bias", "type": "SMA", "timeframe": "15m", "period": 2}],
        bias={
            "conditions": [{"left": "bias", "operator": "greater_than", "right": 1000}]
        },
    )
    assert run(s, bars, Settings())["trades"] == []


def test_prefix_invariance():
    s = strat(
        indicators=[{"id": "ema", "type": "EMA", "period": 3, "timeframe": "15m"}],
        entry={
            "conditions": [
                {"left": "close", "operator": "crosses_above", "right": "ema"}
            ]
        },
    )
    bars = demo(s.market, 500)
    a = run(s, bars[:317], Settings())
    b = run(s, bars, Settings())
    assert [t for t in a["trades"] if t["exit_bar"] < 316] == [
        t for t in b["trades"] if t["exit_bar"] < 316
    ]


def test_structure_features_causal():
    s = strat(
        indicators=[
            {"id": "trend", "type": "STRUCTURE_BIAS", "timeframe": "15m"},
            {"id": "range", "type": "RANGE_POSITION", "timeframe": "15m"},
        ],
        swing_length=1,
    )
    bars = demo(s.market, 100)
    a = vals(s, bars)
    b = vals(s, bars[:67])
    for k in ("trend", "range"):
        np.testing.assert_equal(a[k][:67], b[k])
        assert np.isfinite(a[k]).any()


def test_displacement_uses_prior_bodies():
    state = AdvancedStructure(1)
    for i in range(14):
        assert ("displacement", "bullish") not in state.update(c(i, 100, 102, 99, 101))
    assert ("displacement", "bullish") in state.update(c(14, 100, 104, 99, 103))


def test_order_block_and_equal_highs():
    state = AdvancedStructure(1)
    bars = [
        c(0, 100, 102, 98, 101),
        c(1, 104, 110, 99, 105),
        c(2, 104, 106, 98, 101),
        c(3, 104, 110.05, 99, 105),
        c(4, 104, 106, 98, 101),
        c(5, 109, 113, 108, 112),
    ]
    out = [state.update(x) for x in bars]
    assert ("equal_highs", "bearish") in out[4] and out[5][("order_block", "bullish")][
        "zone"
    ] == {"bottom": 98, "top": 106}


def test_direct_2y_allowed():
    assert (
        DataRequest(source="binance", start_ms=0, end_ms=210240 * B, count=210240).count
        == 210240
    )


def test_critic_preserves_bias_indicator(monkeypatch):
    s = strat(
        indicators=[{"id": "htf", "type": "STRUCTURE_BIAS", "timeframe": "4h"}],
        bias={"conditions": [{"left": "htf", "operator": "equal_to", "right": 1}]},
    )
    bad = agent.candidate(s).model_dump(mode="json")
    bad["indicators"][0]["timeframe"] = "1h"
    monkeypatch.setattr(
        agent, "ask_gemini", lambda p: {"strategy": bad, "rationale": "test"}
    )
    with pytest.raises(agent.AIOutputError):
        agent._propose_variant(s, {}, [])


def test_api_mtf():
    from fastapi.testclient import TestClient
    from app.main import app

    s = strat(
        indicators=[{"id": "htf", "type": "EMA", "timeframe": "15m", "period": 2}]
    )
    req = BacktestRequest(strategy=s, data=DataRequest(count=150))
    response = TestClient(app).post("/api/backtest", json=req.model_dump(mode="json"))
    assert response.status_code == 200, response.text
    assert response.json()["candle_count"] == 150


def test_4h_only_visible_at_4h_close():
    bars = [c(i, 100 + i, 102 + i, 98 + i, 101 + i) for i in range(97)]
    s = strat(indicators=[{"id": "htf", "type": "SMA", "timeframe": "4h", "period": 2}])
    a = vals(s, bars)["htf"]
    assert np.isnan(a[:95]).all() and a[95] == 172 and a[96] == 172


def test_mtf_research_sample():
    from app.agent import research

    req = BacktestRequest.model_validate_json(
        (Path(__file__).resolve().parents[1] / "examples" / "mtf_demo.json").read_text()
    )
    req.data.count = 2000
    report = research(req)
    assert report["proposal"]["strategy"]["bias"] == req.strategy.bias.model_dump(
        mode="json"
    )
    assert report["splits"] == {"development": 1200, "validation": 400, "holdout": 400}
    assert report["selection"]["verdict"] in (
        "INSUFFICIENT_DATA",
        "NO_VALIDATED_EDGE",
        "POSITIVE_IN_TESTS_NOT_PROVEN",
    )


def test_mtf_parser_example(monkeypatch):
    req = BacktestRequest.model_validate_json(
        (
            Path(__file__).resolve().parents[1] / "examples" / "mtf_2y_api.json"
        ).read_text()
    )

    def ask(prompt):
        assert "market.timeframe is the execution" in prompt
        return {
            "status": "draft",
            "questions": [],
            "assumptions": [],
            "strategy": req.strategy.model_dump(mode="json"),
        }

    monkeypatch.setattr(agent, "ask_gemini", ask)
    r = agent.parse_strategy("4H bias, 15m sweep, 5m entry")
    assert r["strategy"]["sequence"][0]["timeframe"] == "15m"
    assert r["requires_user_approval"]
