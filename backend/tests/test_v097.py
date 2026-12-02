"""Release candidate acceptance and causal execution regression tests."""

import copy, json
from pathlib import Path
import pytest
from app.schemas import Strategy, BacktestRequest, Settings
from app.backtester import run
from app.market_audit import audit_market
from app.independent_indicators import reference_features
from app.research_v4 import fingerprint as candle_hash
from app.semantic_audit import audit, preflight
from app.semantic_equivalence import fingerprint
from app.compare_runs import compare
from app.adaptive_research import follow_up, exit_candidates
from test_v096 import base, bars, group, ZERO

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize(
    "side,rows,stop",
    [
        ("long", [(100, 100, 100, 100), (100, 111, 96, 104), (104, 105, 99, 102)], 100),
        ("short", [(100, 100, 100, 100), (100, 104, 89, 96), (96, 101, 95, 98)], 100),
    ],
)
def test_touch_vs_close(side, rows, stop):
    d = base(side)
    d["position_exit"] = {"max_holding_bars": 10}
    d["risk"]["exit_management"] = {
        "breakeven": {"trigger_r": 2, "trigger_mode": "touch"},
        "partial_targets": [{"at_r": 2, "quantity_percent": 50}],
    }
    cs = bars(rows)
    s = Strategy.model_validate(d)
    out = run(s, cs, ZERO)
    t = out["trades"][0]
    assert (
        t["exit_reason"] == "stop"
        and t["exit"] == stop
        and t["partial_exit_count"] == 1
    )
    assert t["stop_history"][1]["effective_timestamp"] == 600000
    assert t["stop_history"][1]["trigger_price"] == (111 if side == "long" else 89)
    assert t["exit_fills"][0]["quantity"] == pytest.approx(t["quantity"] / 2)
    d["risk"]["exit_management"]["breakeven"]["trigger_mode"] = "close"
    legacy = run(Strategy.model_validate(d), cs, ZERO)["trades"][0]
    assert (
        legacy["active_stop"] == legacy["stop"]
        and legacy["exit_reason"] == "end_of_data"
    )


def test_touch_never_retroactive():
    d = base()
    d["risk"]["exit_management"] = {
        "breakeven": {"trigger_r": 2, "trigger_mode": "touch"},
        "partial_targets": [{"at_r": 2, "quantity_percent": 50}],
    }
    t = run(
        Strategy.model_validate(d),
        bars([(100, 100, 100, 100), (100, 111, 94, 104), (104, 105, 100, 102)]),
        ZERO,
    )["trades"][0]
    assert (
        t["exit_reason"] == "stop_ambiguous"
        and t["partial_exit_count"] == 0
        and len(t["stop_history"]) == 1
    )


def test_touch_gap_next_bar():
    d = base()
    d["risk"]["exit_management"] = {
        "breakeven": {"trigger_r": 2, "trigger_mode": "touch"}
    }
    t = run(
        Strategy.model_validate(d),
        bars([(100, 100, 100, 100), (100, 111, 96, 104), (98, 105, 97, 102)]),
        ZERO,
    )["trades"][0]
    assert t["exit_reason"] == "stop_gap" and t["exit"] == 98


def test_explicit_breakeven_semantics():
    d = base()
    d["risk"]["exit_management"] = {"breakeven": {"trigger_r": 2}}
    assert (
        audit("Move the remaining stop to breakeven after 2R is reached.", d)[
            "mismatched"
        ]
        == 1
    )
    d["risk"]["exit_management"]["breakeven"]["trigger_mode"] = "touch"
    assert (
        audit("Move the remaining stop to breakeven after 2R is reached.", d)[
            "mismatched"
        ]
        == 0
    )
    assert (
        audit("Move stop to breakeven when a candle closes above 2R.", d)["mismatched"]
        == 1
    )
    assert preflight("Move stop to breakeven immediately when 2R is reached.")


def test_legacy_default_and_fingerprint():
    d = base()
    d["risk"]["exit_management"] = {"breakeven": {"trigger_r": 2}}
    assert (
        Strategy.model_validate(d).risk.exit_management.breakeven.trigger_mode
        == "close"
    )
    a = copy.deepcopy(d)
    a["risk"]["take_profit"]["value"] = 5
    assert fingerprint(a) == fingerprint(d)
    a["risk"]["exit_management"]["breakeven"]["trigger_mode"] = "touch"
    assert fingerprint(a) != fingerprint(d)


def test_reference_daily_ema_no_future_and_partial_buckets():
    d = base(tf="4h")
    d["indicators"] = [{"id": "daily", "type": "EMA", "period": 2, "timeframe": "1d"}]
    s = Strategy.model_validate(d)
    cs = bars([(100 + i, 101 + i, 99 + i, 100 + i) for i in range(18)], "4h")
    f = reference_features(s, cs)["daily"]
    assert (
        f[10] != f[10]
        and f[11] == pytest.approx((105 + 2 * 111) / 3)
        and f[16] == f[11]
        and f[17] == pytest.approx((f[11] + 2 * 117) / 3)
    )
    assert reference_features(s, cs[:13])["daily"][12] == f[12]
    g = reference_features(s, cs[1:])["daily"]
    assert g[14] != g[14] and g[-1] == pytest.approx((111 + 2 * 117) / 3)


def test_managed_market_audit_detects_tampered_trigger():
    d = base()
    d["risk"]["exit_management"] = {
        "breakeven": {"trigger_r": 2, "trigger_mode": "touch"},
        "partial_targets": [{"at_r": 2, "quantity_percent": 50}],
    }
    cs = bars([(100, 100, 100, 100), (100, 111, 96, 104), (104, 105, 99, 102)])
    req = BacktestRequest(
        strategy=d, data={"source": "inline", "candles": cs}, settings=ZERO
    )
    out = run(req.strategy, cs, ZERO)
    out["dataset"] = {"sha256": candle_hash(cs)}
    a = audit_market(req, out, cs)
    assert (
        a["status"] == "PARTIAL"
        and a["failed"] == 0
        and a["coverage"]["recorded_managed_fill_checks"]
    )
    bad = copy.deepcopy(out)
    bad["trades"][0]["stop_history"][1]["trigger_price"] = 120
    assert audit_market(req, bad, cs)["status"] == "FAIL"


def test_followup_evidence_budget_and_protection():
    req = BacktestRequest.model_validate_json(
        (ROOT / "examples/scalp_5m_api.json").read_text()
    )
    s = req.strategy
    xs = exit_candidates(s)
    assert xs
    candidate = xs[0][0]

    def m(n, ret, dd):
        return {"total_trades": n, "net_return_pct": ret, "max_drawdown_pct": dd}

    assert (
        follow_up(
            s,
            {"original": s, "v": candidate},
            {"original": m(30, -5, 5), "v": m(0, 0, 0)},
            20,
        )
        is None
    )
    new, meta = follow_up(
        s,
        {"original": s, "v": candidate},
        {"original": m(30, -5, 5), "v": m(30, -1, 3)},
        20,
    )
    assert (
        meta["parent_id"] == "v"
        and meta["round"] == 2
        and new.market == s.market
        and new.direction == s.direction
    )
    assert (
        new.risk.stop_loss == candidate.risk.stop_loss
        and new.risk.account_risk_usdt == s.risk.account_risk_usdt
    )


def test_exact_request_parity_and_tamper(monkeypatch, tmp_path):
    from app import cli
    from app.visual import visual_backtest

    d = json.loads((ROOT / "examples/scalp_5m_api.json").read_text())
    d["data"] = {"source": "demo", "count": 500}
    req = BacktestRequest.model_validate(d)
    path = tmp_path / "req.json"
    path.write_text(req.model_dump_json())
    dest = tmp_path / "result.json"
    monkeypatch.setattr("sys.argv", ["app.cli", str(path), "--output", str(dest)])
    cli.main()
    a = json.loads(dest.read_text())
    b = visual_backtest(req)
    assert compare(a, b)["status"] == "PASS"
    b["trades"][0]["entry"] += 1
    assert compare(a, b)["status"] == "FAIL"


@pytest.mark.parametrize(
    "side,op,prev,cur",
    [("long", "crosses_above", 100, 101), ("short", "crosses_below", 100, 99)],
)
def test_crossover_equality(side, op, prev, cur):
    from app.backtester import evaluate
    from app.schemas import ConditionGroup

    g = ConditionGroup.model_validate(group("close", op, 100))
    assert evaluate(g, {"close": [prev, cur]}, 1) is True


def test_two_sided_crossover_audit_exact():
    d = json.loads((ROOT / "examples/swing_advanced_2y_api.json").read_text())[
        "strategy"
    ]
    prompt = "Buy when price is above the last confirmed daily EMA 200 and the 4-hour EMA 20 crosses above EMA 50. Sell short when price is below the last confirmed daily EMA 200 and the 4-hour EMA 20 crosses below EMA 50."
    assert audit(prompt, d)["mismatched"] == 0
    bad = copy.deepcopy(d)
    bad["entries"]["long"]["conditions"][1] = {
        "left": "ema20",
        "operator": "greater_than",
        "right": "ema50",
    }
    assert audit(prompt, bad)["mismatched"] >= 1


def test_high_research_budget_and_holdout_order(monkeypatch, tmp_path):
    from app import research_analyst as v9, research_v4 as v4

    monkeypatch.setenv("QUANTCRITIC_RESEARCH_DB", str(tmp_path / "research.db"))
    d = json.loads((ROOT / "examples/scalp_5m_api.json").read_text())
    d["data"] = {"source": "demo", "count": 800}
    req = BacktestRequest.model_validate(d)
    seen = []
    orig = v4.run

    def observed(s, c, settings, trade_start=0):
        seen.append((len(c), trade_start))
        return orig(s, c, settings, trade_start=trade_start)

    monkeypatch.setattr(v4, "run", observed)
    r = v9.research_v9(
        req,
        False,
        v4.ResearchOptions(experiments=6, folds=2, simulations=100, min_trades=10),
    )
    assert (
        1 < len(r["experiments"]) <= 7 and r["hypothesis_screening"]["evaluated"] <= 6
    )
    assert r["hypothesis_screening"]["follow_up"]["status"] in ("FALLBACK", "EVALUATED")
    final = [x for x in seen if x[0] == 800]
    assert final and final == seen[-len(final) :] and len(final) <= 2
    assert all(x[1] == 640 for x in final)
    assert r["analyst"]["selection_locked_before_holdout"]
    json.dumps(r, allow_nan=False)
