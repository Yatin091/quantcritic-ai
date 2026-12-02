import json, copy
from pathlib import Path
import pytest
from app.schemas import Strategy, Settings, Candle, BacktestRequest
from app.backtester import run
from app.execution_audit import audit_ledger
from app.semantic_audit import preflight, audit
from app.flexible import flexible_strategy
from app.visual_annotations import build_annotations
from app.trade_evidence import native_evidence
from app.visual import visual_backtest

ROOT = Path(__file__).resolve().parents[1]
STEP = 300000
PROMPT = "Trade BTCUSDT on 5m. Daily UTC candle at 00:00. Bullish long, bearish short, doji skip. Stop loss 200 USDT price distance. Take profit 1000 USDT price distance. Account risk 1%. No leverage. One trade per UTC day. One open position. Next candle open. After 1:3R make trade breakeven."


def strat(**kwargs):
    d = flexible_strategy(PROMPT)
    d["risk"].update(kwargs)
    return Strategy.model_validate(d)


def bars(*rows):
    return [
        Candle(timestamp=i * STEP, open=o, high=h, low=l, close=c, volume=1)
        for i, (o, h, l, c) in enumerate(rows)
    ]


def settings(**kwargs):
    return Settings(
        initial_capital=10000,
        fee_bps=kwargs.get("fee_bps", 0),
        slippage_bps=kwargs.get("slippage_bps", 0),
    )


def request(s, cs, st):
    return BacktestRequest(
        strategy=s, data={"source": "inline", "candles": cs}, settings=st
    ).model_dump(mode="json")


@pytest.mark.parametrize("side", [1, -1])
def test_be_touch_long_short(side):
    cs = bars(
        (
            10000 - side * 10,
            max(10000 - side * 10, 10000),
            min(10000 - side * 10, 10000),
            10000,
        ),
        (
            10000,
            10610 if side == 1 else 10050,
            9950 if side == 1 else 9390,
            10000 + side * 300,
        ),
        (
            10000 + side * 300,
            10320 if side == 1 else 10010,
            9990 if side == 1 else 9680,
            10000,
        ),
    )
    s = strat()
    st = settings()
    r = run(s, cs, st)
    t = r["trades"][0]
    assert (
        t["direction"] == ("long" if side == 1 else "short")
        and t["entry_timestamp"] == STEP
    )
    assert t["stop"] == 10000 - side * 200 and t["target"] == 10000 + side * 1000
    assert (
        t["stop_history"][1]["effective_timestamp"] == 2 * STEP
        and t["stop_history"][1]["stop"] == 10000
    )
    assert t["exit_timestamp"] == 2 * STEP and t["exit"] == 10000 and t["net_pnl"] == 0
    assert audit_ledger(request(s, cs, st), r)["status"] == "PASS"


def test_stop_first_when_trigger_and_initial_stop_hit():
    t = run(
        strat(),
        bars((9990, 10000, 9990, 10000), (10000, 10620, 9790, 10010)),
        settings(),
    )["trades"][0]
    assert t["exit"] == 9800 and len(t["stop_history"]) == 1


def test_be_not_retroactive_on_trigger_bar():
    t = run(
        strat(),
        bars(
            (9990, 10000, 9990, 10000),
            (10000, 10620, 9900, 10010),
            (10010, 10100, 10005, 10050),
        ),
        settings(),
    )["trades"][0]
    assert (
        t["exit_reason"] == "end_of_data"
        and t["exit"] == 10050
        and t["stop_history"][1]["effective_timestamp"] == 2 * STEP
    )


def test_be_close_mode():
    s = strat(exit_management={"breakeven": {"trigger_r": 3, "trigger_mode": "close"}})
    t = run(
        s,
        bars(
            (9990, 10000, 9990, 10000),
            (10000, 10620, 9900, 10010),
            (10010, 10100, 9900, 10050),
        ),
        settings(),
    )["trades"][0]
    assert len(t["stop_history"]) == 1


def test_partial_trailing_and_time_exit_with_costs():
    s = strat(
        take_profit={"type": "risk_reward", "value": 5},
        exit_management={
            "partial_targets": [{"at_r": 1, "quantity_percent": 25}],
            "breakeven": {"trigger_r": 1, "trigger_mode": "touch"},
            "trailing_stop": {
                "type": "price_distance",
                "value": 100,
                "activation_r": 1,
            },
        },
    )
    d = s.model_dump()
    d["position_exit"] = {"max_holding_bars": 2}
    s = Strategy.model_validate(d)
    cs = bars(
        (9990, 10000, 9990, 10000),
        (10000, 10300, 9990, 10250),
        (10250, 10380, 10200, 10320),
        (10320, 10330, 10250, 10300),
    )
    st = settings(fee_bps=4, slippage_bps=2)
    r = run(s, cs, st)
    t = r["trades"][0]
    assert [x["reason"] for x in t["exit_fills"]] == ["partial_target", "time_exit"]
    assert t["exit_timestamp"] == 3 * STEP and len(t["stop_history"]) == 3
    assert audit_ledger(request(s, cs, st), r)["status"] == "PASS"


def test_tick_be_rounded_fill(monkeypatch):
    from app import scheduled

    monkeypatch.setattr(
        scheduled,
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
    s = strat(
        point_size_source="exchange_tick_size",
        stop_loss={"type": "fixed_points", "value": 2000},
        take_profit={"type": "fixed_points", "value": 10000},
    )
    cs = bars(
        (9990, 10000, 9990, 10000),
        (10000, 10620, 9990, 10300),
        (10300, 10310, 9990, 10000),
    )
    st = settings(fee_bps=4, slippage_bps=2)
    r = run(s, cs, st)
    t = r["trades"][0]
    assert t["net_pnl"] < 0 and t["stop_history"][1]["stop"] == t["entry"]
    assert audit_ledger(request(s, cs, st), r)["status"] == "PASS"
    from app.market_audit import audit_market

    a = audit_market(request(s, cs, st), r, cs)
    assert a["failed"] == 0 and a["status"] == "PARTIAL"
    d = s.model_dump()
    d["risk"]["exit_management"]["trailing_stop"] = {
        "type": "price_distance",
        "value": 100,
        "activation_r": 1,
    }
    with pytest.raises(ValueError, match="tick/lot"):
        Strategy.model_validate(d)


def test_local_prompt_and_conflict_and_missing_be():
    s = strat()
    assert s.risk.exit_management.breakeven.trigger_r == 3
    assert s.schedule.candle_open_time == "00:00"
    assert preflight(
        "Trade BTCUSDT on 5m. At exactly 00:00 UTC candle. Never enter before the 12:00 UTC candle closes."
    )
    assert not preflight(PROMPT)
    assert not any(x["status"] == "mismatch" for x in audit(PROMPT, s)["checks"])
    d = s.model_dump()
    d["risk"]["exit_management"] = None
    assert any(
        x["status"] == "mismatch" and "Breakeven" in x["field"]
        for x in audit(PROMPT, d)["checks"]
    )


def test_visual_annotations_schedule():
    s = strat()
    cs = bars(
        (9990, 10000, 9990, 10000),
        (10000, 10620, 9900, 10300),
        (10300, 10310, 9990, 10000),
    )
    st = settings()
    # Inline visualization uses the same source as the backtest.
    result = visual_backtest(BacktestRequest.model_validate(request(s, cs, st)))
    marks = result["trade_evidence"]["annotations"][0]
    assert [m["label"] for m in marks] == ["00:00 UTC LONG signal", "BE active"]
    assert [m["timestamp"] for m in marks] == [0, 2 * STEP]


def test_exact_ema_columns_and_cross_marks():
    d = json.loads((ROOT / "examples/ema.json").read_text())
    d["data"] = {"source": "demo", "count": 1500}
    req = BacktestRequest.model_validate(d)
    res = visual_backtest(req)
    ev = res["trade_evidence"]
    assert ev["indicators"] and all(
        len(x["values"]) == len(ev["rows"]) for x in ev["indicators"]
    )
    from app.market_data import fetch

    cs = fetch(req.strategy.market, req.data)
    r = run(req.strategy, cs, req.settings, visual_features=True)
    stamp = {c.timestamp: i for i, c in enumerate(cs)}
    for x in ev["indicators"]:
        for row, value in zip(ev["rows"], x["values"]):
            if value is not None:
                assert value == r["_visual_features"][x["id"]][stamp[row[0]]]
    assert any("crosses" in a["label"] for marks in ev["annotations"] for a in marks)


def test_zone_geometry_uses_recorded_bounds():
    d = json.loads((ROOT / "examples/smc_acceptance_v0971.json").read_text())
    s = Strategy.model_validate(d["strategy"])
    cs = bars(
        (9990, 10000, 9990, 10000),
        (10000, 10620, 9900, 10300),
        (10300, 10310, 9990, 10000),
    )
    rule = next(x for x in s.setups.long.sequence if x.event == "fvg")
    t = {
        "direction": "long",
        "signal_timestamp": STEP,
        "entry_timestamp": 2 * STEP,
        "exit_timestamp": 2 * STEP,
        "events": {
            rule.id: {"timestamp": STEP, "zone": {"bottom": 10000, "top": 10010}}
        },
    }
    ev = native_evidence(cs, [t], timeframe="5m")
    m = build_annotations(s, cs, [t], ev, {})["annotations"][0][0]
    assert (m["kind"], m["low"], m["high"]) == ("zone", 10000, 10010)


def test_one_trade_per_utc_day_and_doji_skip():
    cs = []
    for i in range(3 * 288):
        o, h, l, c = (10000, 10000, 10000, 10000)
        if i == 0:
            o, h, l, c = (9990, 10000, 9990, 10000)
        elif i == 1:
            h = 11010
        elif i == 576:
            o, h, l, c = (10010, 10010, 10000, 10000)
        elif i == 577:
            l = 8990
        cs.append(Candle(timestamp=i * STEP, open=o, high=h, low=l, close=c, volume=1))
    r = run(strat(), cs, settings())
    assert len(r["trades"]) == 2
    assert [t["entry_timestamp"] for t in r["trades"]] == [STEP, 577 * STEP]
    assert [t["direction"] for t in r["trades"]] == ["long", "short"]
    assert r["schedule_stats"]["doji"] == 1
