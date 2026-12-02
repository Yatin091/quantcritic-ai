"""Calendar and exit-management combinations across independent entry families."""

from datetime import datetime, timezone
import pytest
from app.schemas import Strategy, Settings, Candle, BacktestRequest
from app.flexible import flexible_strategy
from app.semantic_audit import preflight, audit
from app.backtester import run
from app.execution_audit import audit_ledger
from app.market_audit import audit_market
from app.research_v4 import build_variant, FilterSpec
from test_price_action_v094 import strategy as ob, bars as ob_bars
from test_scheduled_v098 import request, bars
from test_profit_lock_v099 import strategy as scheduled
from test_v071 import MTF

STEP = 300000
DAY = 86400000
MON = int(datetime(2024, 11, 25, tzinfo=timezone.utc).timestamp() * 1000)
FRI = MON + 4 * DAY
ST = Settings(initial_capital=10000, fee_bps=0, slippage_bps=0)
WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday"]


def shift(cs, t):
    return [c.model_copy(update={"timestamp": c.timestamp + t}) for c in cs]


def build(d, **updates):
    return Strategy.model_validate({**d.model_dump(), **updates})


def both():
    return build(
        scheduled(),
        schedule=None,
        direction="both",
        entries={
            "long": {
                "mode": "all",
                "conditions": [
                    {"left": "close", "operator": "greater_than", "right": "open"}
                ],
            },
            "short": {
                "mode": "all",
                "conditions": [
                    {"left": "close", "operator": "less_than", "right": "open"}
                ],
            },
        },
        allowed_weekdays=WEEKDAYS,
        max_trades_per_day=1,
    )


@pytest.mark.parametrize("side", [1, -1])
def test_ordinary_entry_weekdays_and_daily_cap(side):
    s = both()
    cs = []
    for i in range(7 * 288):
        o = 88000
        cl = o + side * 5
        hi = max(o, cl)
        lo = min(o, cl)
        if i % 2:
            hi = 89300 if side == 1 else 88010
            lo = 87990 if side == 1 else 86700
            cl = o
        cs.append(
            Candle(
                timestamp=MON + i * STEP, open=o, close=cl, high=hi, low=lo, volume=1
            )
        )
    r = run(s, cs, ST)
    assert len(r["trades"]) == 5
    assert all(
        t["direction"] == ("long" if side == 1 else "short") for t in r["trades"]
    )
    assert (
        r["schedule_stats"]["weekday_excluded"] > 0
        and r["schedule_stats"]["daily_limit"] > 0
    )
    assert audit_ledger(request(s, cs, ST), r)["status"] == "PASS"
    assert audit_market(request(s, cs, ST), r, cs)["failed"] == 0
    bad = build(s, allowed_weekdays=["saturday"])
    assert audit_ledger(request(bad, cs, ST), r)["status"] == "FAIL"


@pytest.mark.parametrize("short", [False, True])
def test_smc_calendar_applies_to_matched_event(short):
    s = build(ob(), allowed_weekdays=WEEKDAYS)
    st = Settings(initial_capital=100000, fee_bps=0, slippage_bps=0)
    cs = shift(ob_bars(short), MON)
    r = run(s, cs, st)
    assert len(r["trades"]) == 1 and "ob" in r["trades"][0]["events"]
    assert not run(s, shift(ob_bars(short), MON + 5 * DAY), st)["trades"]
    assert audit_ledger(request(s, cs, st), r)["status"] == "PASS"
    assert (
        build_variant(
            s,
            FilterSpec(
                indicator="EMA", period=20, operator="greater_than", rationale="test"
            ),
        ).allowed_weekdays
        == WEEKDAYS
    )


def test_actual_ema_crossing_weekday_and_local_parser():
    p = "Trade BTCUSDT on 5m. LONG only. EMA 9 crosses above EMA 15. Stop loss 200 USDT price distance. Target 4R. Next candle open. Trade only on weekdays (UTC). One trade per UTC day. Profit lock at 3R: move stop to +1R on touch."
    s = Strategy.model_validate(flexible_strategy(p))
    assert not preflight(p) and audit(p, s)["mismatched"] == 0
    assert s.allowed_weekdays == WEEKDAYS and s.max_trades_per_day == 1
    prices = [88000 - i * 50 for i in range(24)] + [86850 + i * 100 for i in range(24)]
    cs = [
        Candle(
            timestamp=MON + i * STEP, open=x, high=x + 5, low=x - 5, close=x, volume=1
        )
        for i, x in enumerate(prices)
    ]
    assert len(run(s, cs, ST)["trades"]) == 1
    assert not run(s, shift(cs, 5 * DAY), ST)["trades"]
    assert audit(p, build(s, allowed_weekdays=None))["mismatched"] > 0
    assert (
        Strategy.model_validate(
            flexible_strategy(MTF + " Trade only on weekdays (UTC).")
        ).allowed_weekdays
        == WEEKDAYS
    )


def test_friday_signal_saturday_entry_is_blocked_and_friday_position_managed():
    s = both()
    cs = shift(
        bars(
            (87990, 88000, 87990, 88000),
            (88000, 88610, 87950, 88500),
            (88500, 88520, 88190, 88200),
        ),
        FRI + DAY - 2 * STEP,
    )
    r = run(s, cs, ST)
    assert len(r["trades"]) == 1 and r["trades"][0]["exit_timestamp"] == FRI + DAY
    assert r["trades"][0]["exit"] == 88200
    assert not run(s, shift(cs, STEP), ST)["trades"]


def test_scheduled_condition_exit_session_no_target():
    d = scheduled().model_dump()
    d["risk"]["take_profit"] = {"type": "none"}
    d["risk"]["exit_management"] = None
    d["position_exit"] = {
        "long": {
            "mode": "all",
            "conditions": [
                {"left": "close", "operator": "greater_than", "right": 88100}
            ],
        },
        "max_holding_bars": 6,
    }
    d["trading_window"] = {"timezone": "UTC", "start": "00:05", "end": "00:10"}
    d["allowed_weekdays"] = WEEKDAYS
    s = Strategy.model_validate(d)
    cs = shift(
        bars(
            (87990, 88000, 87990, 88000),
            (88000, 88300, 87950, 88200),
            (88200, 88210, 88190, 88200),
        ),
        MON,
    )
    r = run(s, cs, ST)
    t = r["trades"][0]
    assert (
        t["exit_reason"] == "condition_exit"
        and t["target"] is None
        and t["exit_timestamp"] == MON + 2 * STEP
    )
    assert audit_ledger(request(s, cs, ST), r)["status"] == "PASS"
    assert audit_market(request(s, cs, ST), r, cs)["failed"] == 0
    assert not run(
        build(s, trading_window={"timezone": "UTC", "start": "00:00", "end": "00:05"}),
        cs,
        ST,
    )["trades"]


def test_scheduled_atr_trailing_and_signal_candle_buffer():
    d = scheduled().model_dump()
    d["indicators"] = [{"id": "atr", "type": "ATR", "period": 3}]
    d["risk"]["stop_loss"] = {"type": "signal_candle", "buffer_price_distance": 50}
    d["risk"]["take_profit"] = {"type": "risk_reward", "value": 20}
    d["risk"]["exit_management"] = {
        "trailing_stop": {
            "type": "atr",
            "atr_id": "atr",
            "value": 1,
            "activation_r": 1,
            "activation_mode": "touch",
            "basis": "favorable_extreme",
        }
    }
    cs = shift(
        bars(
            (88000, 88020, 87980, 88000),
            (88000, 88020, 87980, 88000),
            (88000, 88020, 87980, 88000),
            (87990, 88020, 87980, 88000),
            (88000, 88400, 87990, 88380),
            (88380, 88400, 88000, 88100),
        ),
        MON - 3 * STEP,
    )
    s = Strategy.model_validate(d)
    r = run(s, cs, ST)
    t = r["trades"][0]
    assert t["stop"] == 87930 and t["stop_history"][1]["reason"] == "trailing_stop"
    assert (
        audit_ledger(request(s, cs, ST), r)["status"] == "PASS"
        and audit_market(request(s, cs, ST), r, cs)["failed"] == 0
    )


def test_fixed_target_partial_compatibility():
    s = scheduled()
    d = s.model_dump()
    d["risk"]["exit_management"] = {
        "partial_targets": [{"at_r": 1, "quantity_percent": 25}]
    }
    s = Strategy.model_validate(d)
    cs = bars(
        (87990, 88000, 87990, 88000),
        (88000, 88400, 87990, 88300),
        (88300, 89210, 88200, 89200),
    )
    r = run(s, cs, ST)
    assert [x["reason"] for x in r["trades"][0]["exit_fills"]] == [
        "partial_target",
        "target",
    ]
    assert audit_ledger(request(s, cs, ST), r)["status"] == "PASS"


def test_tick_schedule_with_universal_session(monkeypatch):
    from app import scheduled as mod

    monkeypatch.setattr(
        mod,
        "instrument",
        lambda _: {
            "source": "binance_exchangeInfo",
            "point_size": "0.1",
            "quantity_step": "0.001",
            "min_quantity": "0.001",
            "max_quantity": "100",
            "min_notional": "5",
        },
    )
    d = scheduled().model_dump()
    d["risk"].update(
        point_size_source="exchange_tick_size",
        stop_loss={"type": "fixed_points", "value": 2000},
        take_profit={"type": "fixed_points", "value": 12000},
        exit_management=None,
    )
    d["trading_window"] = {"timezone": "UTC", "start": "00:05", "end": "00:10"}
    s = Strategy.model_validate(d)
    cs = shift(bars((87990, 88000, 87990, 88000), (88000, 89300, 87990, 89200)), MON)
    r = run(s, cs, ST)
    assert len(r["trades"]) == 1 and r["instrument"]["source"] == "binance_exchangeInfo"
    assert audit_ledger(request(s, cs, ST), r)["status"] == "PASS"
    bad = build(s, trading_window={"timezone": "UTC", "start": "00:00", "end": "00:05"})
    out = run(bad, cs, ST)
    assert not out["trades"] and out["schedule_stats"]["session_excluded"] == 1
