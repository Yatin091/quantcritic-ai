import copy, json
from pathlib import Path
import pytest
from app.schemas import Strategy, Settings, BacktestRequest
from app.backtester import run
from app.flexible import flexible_strategy
from app.semantic_audit import audit
from app.execution_audit import audit_ledger
from app.market_audit import audit_market
from app.visual import visual_backtest
from test_scheduled_v098 import bars, request, STEP

BASE = "Trade BTCUSDT on 5m. Daily UTC candle at 00:00. Bullish long, bearish short, doji skip. Stop loss 200 USDT price distance. Take profit 1200 USDT price distance. Risk-to-reward ratio 1:6. Account risk 1%. No leverage. One trade per UTC day. One open position. Next candle open."
LOCK = " Profit lock at 3R: move stop to +1R on touch."
TRAIL = " Trail stop by 2R after 3R touch using favorable extreme."
ST = Settings(initial_capital=10000, fee_bps=0, slippage_bps=0)


def strategy(extra=LOCK):
    return Strategy.model_validate(flexible_strategy(BASE + extra))


def mirror(side, *rows):
    if side == 1:
        return bars(*rows)
    return bars(
        *[(176000 - o, 176000 - l, 176000 - h, 176000 - c) for o, h, l, c in rows]
    )


@pytest.mark.parametrize("side", [1, -1])
def test_exact_lock_long_short(side):
    s = strategy()
    cs = mirror(
        side,
        (87990, 88000, 87990, 88000),
        (88000, 88600, 87950, 88500),
        (88500, 88520, 88190, 88200),
    )
    r = run(s, cs, ST)
    t = r["trades"][0]
    assert t["exit"] == 88000 + side * 200 and t["target"] == 88000 + side * 1200
    change = t["stop_history"][1]
    assert (
        change["reason"] == "profit_lock"
        and change["effective_timestamp"] == 2 * STEP
        and change["lock_r"] == 1
    )
    assert audit_ledger(request(s, cs, ST), r)["status"] == "PASS"
    assert audit_market(request(s, cs, ST), r, cs)["failed"] == 0
    ev = visual_backtest(BacktestRequest.model_validate(request(s, cs, ST)))[
        "trade_evidence"
    ]
    assert any(x["label"] == "+1R locked" for x in ev["annotations"][0])
    tampered = copy.deepcopy(r)
    tampered["trades"][0]["stop_history"][1]["stop"] = 88000
    assert audit_ledger(request(s, cs, ST), tampered)["status"] == "FAIL"
    assert audit_market(request(s, cs, ST), tampered, cs)["failed"] > 0


@pytest.mark.parametrize("side", [1, -1])
def test_continuous_r_trailing(side):
    s = strategy(LOCK + TRAIL)
    cs = mirror(
        side,
        (87990, 88000, 87990, 88000),
        (88000, 88600, 87950, 88500),
        (88500, 88800, 88400, 88700),
        (88700, 88750, 88500, 88600),
        (88600, 88650, 88390, 88450),
    )
    r = run(s, cs, ST)
    t = r["trades"][0]
    assert [x["stop"] for x in t["stop_history"]] == [
        88000 - side * 200,
        88000 + side * 200,
        88000 + side * 400,
    ]
    assert t["exit"] == 88000 + side * 400
    assert audit_ledger(request(s, cs, ST), r)["status"] == "PASS"
    assert audit_market(request(s, cs, ST), r, cs)["failed"] == 0


@pytest.mark.parametrize("side", [1, -1])
def test_stop_first_trigger_bar_and_no_retroactive_lock(side):
    s = strategy()
    cs = mirror(
        side,
        (87990, 88000, 87990, 88000),
        (88000, 88610, 87790, 88500),
        (88500, 88520, 88190, 88200),
    )
    t = run(s, cs, ST)["trades"][0]
    assert t["exit"] == 88000 - side * 200 and len(t["stop_history"]) == 1
    cs = mirror(
        side,
        (87990, 88000, 87990, 88000),
        (88000, 88610, 88000, 88500),
        (88500, 88520, 88300, 88400),
    )
    t = run(s, cs, ST)["trades"][0]
    assert t["exit_reason"] == "end_of_data" and t["exit"] == 88000 + side * 400


def test_step_lock_gap_close_and_validation():
    s = strategy(LOCK + " Profit lock at 4R: move stop to +2R on touch.")
    cs = bars(
        (87990, 88000, 87990, 88000),
        (88000, 88810, 87990, 88700),
        (88300, 88400, 88200, 88300),
    )
    t = run(s, cs, ST)["trades"][0]
    assert (
        t["stop_history"][1]["stop"] == 88400
        and t["exit"] == 88300
        and t["exit_reason"] == "stop_gap"
    )
    s = strategy(" Profit lock at 3R: move stop to +1R on close.")
    t = run(s, cs, ST)["trades"][0]
    assert t["stop_history"][1]["stop"] == 88200
    with pytest.raises(ValueError):
        strategy(" Profit lock at 3R: move stop to +3R on touch.")
    with pytest.raises(ValueError):
        strategy(" Profit lock at 6R: move stop to +1R on touch.")
    with pytest.raises(ValueError):
        strategy(LOCK + " Profit lock at 4R: move stop to +0.5R on touch.")


def test_semantics_reject_fake_breakeven_and_omitted_trailing():
    s = strategy()
    bad = s.model_dump()
    bad["risk"]["exit_management"] = {
        "breakeven": {"trigger_r": 3, "trigger_mode": "touch"}
    }
    assert audit(BASE + LOCK, s)["mismatched"] == 0
    assert audit(BASE + LOCK, bad)["mismatched"] > 0
    assert audit(BASE + LOCK + TRAIL, s)["mismatched"] > 0
    assert audit(BASE + LOCK + TRAIL, strategy(LOCK + TRAIL))["mismatched"] == 0
    assert (
        audit(
            "When the price touches 3R (600 USDT favorable price movement), move the stop loss to positive 1R (200 USDT profit from the entry price).",
            bad,
        )["mismatched"]
        > 0
    )
    assert (
        audit(
            "When the price touches 3R (600 USDT favorable price movement), move the stop loss to positive 1R (200 USDT profit from the entry price).",
            s,
        )["mismatched"]
        == 0
    )


def test_regular_indicator_entry_uses_same_lock_engine():
    d = strategy().model_dump()
    d.update(
        direction="long",
        schedule=None,
        entry={
            "mode": "all",
            "conditions": [
                {"left": "close", "operator": "greater_than", "right": "open"}
            ],
        },
    )
    s = Strategy.model_validate(d)
    cs = bars(
        (87990, 88000, 87990, 88000),
        (88000, 88600, 87950, 88500),
        (88500, 88520, 88190, 88200),
    )
    r = run(s, cs, ST)
    t = r["trades"][0]
    assert t["exit"] == 88200 and t["stop_history"][1]["reason"] == "profit_lock"
    assert audit_ledger(request(s, cs, ST), r)["status"] == "PASS"


def test_touch_is_not_close_and_close_trailing_legacy():
    cs = bars(
        (87990, 88000, 87990, 88000),
        (88000, 88600, 87950, 88100),
        (88100, 88110, 87990, 88000),
    )
    s = strategy(" Profit lock at 3R: move stop to +1R on close.")
    assert len(run(s, cs, ST)["trades"][0]["stop_history"]) == 1
    s = strategy(" Trail stop by 2R after 3R close using close.")
    assert len(run(s, cs, ST)["trades"][0]["stop_history"]) == 1


def test_lock_with_costs_and_no_leverage():
    st = Settings(initial_capital=10000, fee_bps=4, slippage_bps=2)
    s = strategy()
    cs = bars(
        (87990, 88000, 87990, 88000),
        (88000, 88640, 87950, 88500),
        (88500, 88520, 88190, 88200),
    )
    r = run(s, cs, st)
    t = r["trades"][0]
    assert (
        t["stop_history"][1]["stop"] == pytest.approx(t["entry"] + 200)
        and t["net_pnl"] < t["quantity"] * 200
    )
    assert (
        t["entry"] * t["quantity"] <= 10000
        and audit_ledger(request(s, cs, st), r)["status"] == "PASS"
    )


def test_local_api_draft_without_gemini(tmp_path, monkeypatch):
    from app.intelligence import parse_adaptive

    monkeypatch.setenv("QUANTCRITIC_MEMORY_DB", str(tmp_path / "memory.db"))

    def no_provider(*args):
        raise AssertionError("local controlled grammar must not invoke provider")

    out = parse_adaptive(BASE + LOCK + TRAIL, no_provider)
    assert (
        out["status"] == "draft"
        and out["strategy"]["risk"]["exit_management"]["stop_locks"][0]["lock_r"] == 1
    )
    assert out["requires_user_approval"]
