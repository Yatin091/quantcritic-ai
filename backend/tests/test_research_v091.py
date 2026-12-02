import json
from pathlib import Path
import pytest
from app.research_presentation import curve, trade_chart, key_observations, evidence_svg
from app import research_v4 as v4, research_analyst as v9
from app.schemas import BacktestRequest, Candle

ROOT = Path(__file__).resolve().parents[1]


def test_curve_preserves_drawdown_extreme_and_endpoints():
    rows = [{"timestamp": i * 60000, "equity": 100 + i / 100} for i in range(10000)]
    rows[401]["equity"] = 1
    result = curve(rows, 100, 100)
    assert (
        len(result) <= 100
        and result[0][0] == 0
        and result[-1][0] == rows[-1]["timestamp"]
    )
    assert max(x[2] for x in result) > 99
    assert min(x[1] for x in result) == -99


def test_trade_chart_no_middle_omitted_and_native_ohlc():
    step = 60000
    candles = [
        Candle(
            timestamp=i * step,
            open=100 + i,
            high=102 + i,
            low=99 + i,
            close=101 + i,
            volume=1,
        )
        for i in range(1000)
    ]
    t = {
        "entry_bar": 40,
        "exit_bar": 900,
        "entry_timestamp": 40 * step,
        "exit_timestamp": 900 * step,
        "entry": 140,
        "exit": 1000,
        "stop": 130,
        "target": 1100,
    }
    c = trade_chart(candles, t, step, 30, 60)
    assert (
        len(c["bars"]) <= 60
        and c["bars"][0][1] == candles[30].open
        and c["bars"][-1][4] == candles[912].close
    )
    assert max(r[2] for r in c["bars"]) == candles[912].high
    assert all(b[0] - a[0] == c["display_ms"] for a, b in zip(c["bars"], c["bars"][1:]))
    assert "ENTRY" in evidence_svg(c, t) and "EXIT" in evidence_svg(c, t)


def test_sample_trade_chart_native_when_short():
    step = 60000
    candles = [
        Candle(
            timestamp=i * step,
            open=100 + i,
            high=102 + i,
            low=99 + i,
            close=101 + i,
            volume=1,
        )
        for i in range(40)
    ]
    c = trade_chart(candles, {"entry_bar": 15, "exit_bar": 16}, step, 10)
    assert c["display_ms"] == step and c["bars"][0] == [10 * step, 110, 112, 109, 111]


def test_weaker_expectancy_is_not_quality_improvement():
    values = {
        "net_return_pct": (-8.11, -6.49),
        "total_trades": (41, 25),
        "expectancy": (-19.78, -25.94),
        "profit_factor": (0.71, 0.63),
    }
    r = {
        "analyst": {
            "selected_is_variant": True,
            "comparisons": {
                "holdout": {
                    k: {"original": o, "selected": s} for k, (o, s) in values.items()
                }
            },
        }
    }
    obs = key_observations(r)
    assert any("expectancy per trade worsened" in x for x in obs) and any(
        "profit factor deteriorated" in x for x in obs
    )


def test_real_evidence_from_existing_executions(monkeypatch, tmp_path):
    monkeypatch.setenv("QUANTCRITIC_RESEARCH_DB", str(tmp_path / "memory.db"))
    obj = json.loads((ROOT / "examples/managed_bollinger_demo.json").read_text())
    obj["data"]["count"] = 1500
    req = BacktestRequest.model_validate(obj)
    fetch = v4.fetch
    run = v4.run
    fetched = []
    holdout = []

    def f(*args):
        candles = fetch(*args)
        fetched.append(candles)
        return candles

    def rr(s, c, settings, trade_start=0):
        out = run(s, c, settings, trade_start=trade_start)
        if len(c) == 1500:
            holdout.append(out)
        return out

    monkeypatch.setattr(v4, "fetch", f)
    monkeypatch.setattr(v4, "run", rr)
    r = v9.research_v9(
        req, False, v4.ResearchOptions(experiments=2, folds=2, simulations=100)
    )
    assert len(fetched) == 1 and 1 <= len(holdout) <= 2
    curves = r["final_holdout"]["curves"]
    assert all(0 < len(v) <= 800 for v in curves.values())
    for side, points in curves.items():
        assert (
            points[0][0] == fetched[0][1200].timestamp
            and points[-1][0] == fetched[0][-1].timestamp
        )
        assert all(x[2] >= 0 for x in points)
        metric = r["final_holdout"][
            "selected_only" if side == "selected" else "original"
        ]
        assert max(p[2] for p in points) == pytest.approx(metric["max_drawdown_pct"])
        for t in r["final_holdout"]["trade_examples"][side]:
            assert t["chart"]["bars"] and len(t["chart"]["bars"]) <= 140
            assert any(
                t["entry_timestamp"]
                // t["chart"]["display_ms"]
                * t["chart"]["display_ms"]
                == x[0]
                for x in t["chart"]["bars"]
            )
    assert (
        r["presentation_version"] == "1.0.2"
        and "Holdout cumulative return" in r["report"]["html"]
        and "Cost attribution and validation context" in r["report"]["html"]
    )
    json.dumps(r, allow_nan=False)
