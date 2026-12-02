import copy
import pytest
from app.schemas import Strategy, Settings, Candle, EventStep, BacktestRequest
from app.flexible import flexible_strategy
from app.semantic_audit import audit, preflight
from app.schedule_days import DAYS
from app.backtester import run
from app.market_audit import audit_market
from app.price_action import Structure, match
from app.multitimeframe import AdvancedStructure
from app.visual import visual_backtest
from test_price_action_v094 import strategy as ob_strategy, bars as ob_bars, H

PROMPT = """### BTCUSDT – EMA 9 & EMA 15 Crossover Strategy

**Market & Timeframe**
- Trade BTCUSDT on the 15-minute timeframe.
- Allow both LONG and SHORT trades.
- Use EMA 9 and EMA 15 calculated on candle closing prices.

**LONG Entry**
- EMA 9 crosses above EMA 15.
- Wait for the signal candle to fully close.
- Enter LONG at the next candle's open.

**SHORT Entry**
- EMA 9 crosses below EMA 15.
- Wait for the signal candle to fully close.
- Enter SHORT at the next candle's open.

**Stop Loss**
- LONG: 200 USDT below the signal candle's low.
- SHORT: 200 USDT above the signal candle's high.

**Take Profit**
- Fixed risk-to-reward ratio of 1:4.
1:2 k baad breakeven

**Execution Rules**
- Only one open position at any time.
- Ignore new signals while a position is open.
- Use confirmed candles only.
- No additional indicators or discretionary filters.
- Do not use future candle information.

Trade only monday,tuesday,wednesday,thrusday,friday"""


def test_exact_prompt_and_dropped_rules():
    d = flexible_strategy(PROMPT)
    assert d is not None
    s = Strategy.model_validate(d)
    assert s.allowed_weekdays == list(DAYS[:5])
    assert (
        s.risk.stop_loss.type == "signal_candle"
        and s.risk.stop_loss.buffer_price_distance == 200
    )
    assert s.risk.exit_management.breakeven.trigger_r == 2
    assert not preflight(PROMPT) and not audit(PROMPT, d)["mismatched"]
    bad = copy.deepcopy(d)
    bad["allowed_weekdays"] = list(DAYS)
    bad["risk"]["stop_loss"] = {"type": "price_distance", "value": 200}
    assert audit(PROMPT, bad)["mismatched"] >= 3
    assert (
        flexible_strategy(PROMPT + "\nOnly enter after a proprietary signal.") is None
    )
    bad = copy.deepcopy(d)
    bad["risk"]["exit_management"] = None
    assert audit(PROMPT, bad)["mismatched"] > 0


@pytest.mark.parametrize("short", [False, True])
def test_strict_ob_origin_and_zone(short):
    d = ob_strategy().model_dump()
    for k in ("long", "short"):
        d["setups"][k]["sequence"][0].update(
            ob_mode="confirmed_impulse", ob_zone="wick"
        )
    s = Strategy.model_validate(d)
    cs = ob_bars(short)
    r = run(s, cs, Settings(initial_capital=100000, fee_bps=0, slippage_bps=0))
    t = r["trades"][0]
    ob = t["events"]["ob"]
    assert ob["origin_timestamp"] == 15 * H and ob["break_timestamp"] == 16 * H
    assert ob["low"] == cs[15].low and ob["high"] == cs[15].high and ob["valid_impulse"]
    assert (
        ob["origin_ohlc"]["open"] == cs[15].open
        and ob["origin_ohlc"]["close"] == cs[15].close
    )
    req = {
        "strategy": d,
        "settings": {"initial_capital": 100000, "fee_bps": 0, "slippage_bps": 0},
        "data": {"source": "inline", "candles": [c.model_dump() for c in cs]},
    }
    vr = visual_backtest(BacktestRequest.model_validate(req))
    marks = vr["trade_evidence"]["annotations"][0]
    assert any(
        a["label"] == "OB origin candle" and a["timestamp"] == 15 * H for a in marks
    )
    assert any(a["label"] == "OB structure break" for a in marks)
    assert "liquidity_pools" not in vr["trade_evidence"]
    assert audit_market(req, r, cs)["failed"] == 0


@pytest.mark.parametrize("short", [False, True])
def test_fresh_sweep_not_reused(short):
    raw = [
        (100, 105, 95, 100),
        (100, 110, 96, 100),
        (100, 104, 97, 100),
        (100, 112, 98, 109),
        (109, 113, 98, 109),
    ]
    if short:
        raw = [(220 - o, 220 - l, 220 - h, 220 - c) for o, h, l, c in raw]
    cs = [
        Candle(timestamp=i * H, open=o, high=h, low=l, close=c, volume=1)
        for i, (o, h, l, c) in enumerate(raw)
    ]
    st = Structure(1)
    events = [st.update(c) for c in cs]
    direction = "bullish" if short else "bearish"
    key = ("liquidity_sweep", direction)
    step = EventStep(
        id="sweep",
        event="liquidity_sweep",
        direction=direction,
        sweep_mode="fresh_pool",
    )
    assert match(step, events[3], cs[3], {})["pivot_timestamp"] == H
    assert match(step, events[4], cs[4], {}) is None


@pytest.mark.parametrize("side", [1, -1])
def test_ema_dynamic_stop_execution_and_fixed_rpt(side):
    d = flexible_strategy(PROMPT)
    d["risk"].update(
        sizing_policy="rpt_initial",
        account_risk_percent=1,
        max_notional_multiple=None,
        account_risk_usdt=None,
    )
    s = Strategy.model_validate(d)
    start = 1794787200000  # Wednesday 2026-11-18 UTC
    start = 1794787200000 // 900000 * 900000
    prices = [88000 - side * i * 50 for i in range(24)] + [
        88000 - side * 1150 + side * i * 100 for i in range(24)
    ]
    cs = [
        Candle(
            timestamp=start + i * 900000,
            open=p,
            high=p + 15,
            low=p - 20,
            close=p,
            volume=1,
        )
        for i, p in enumerate(prices)
    ]
    st = Settings(initial_capital=10000, fee_bps=0, slippage_bps=0)
    r = run(s, cs, st)
    assert r["trades"]
    t = r["trades"][0]
    assert t["direction"] == ("long" if side == 1 else "short")
    c = next(c for c in cs if c.timestamp == t["signal_timestamp"])
    expected = c.low - 200 if side == 1 else c.high + 200
    assert t["stop"] == expected and t["quantity"] == pytest.approx(
        100 / abs(t["entry"] - expected)
    )
    assert t["target"] == pytest.approx(
        t["entry"] + side * 4 * abs(t["entry"] - expected)
    )
    req = {
        "strategy": d,
        "settings": st.model_dump(),
        "data": {"source": "inline", "candles": [x.model_dump() for x in cs]},
    }
    assert audit_market(req, r, cs)["failed"] == 0


def test_ob_audit_rejects_tampered_origin():
    d = ob_strategy().model_dump()
    d["setups"]["long"]["sequence"][0].update(
        ob_mode="confirmed_impulse", ob_zone="wick"
    )
    s = Strategy.model_validate(d)
    cs = ob_bars()
    st = Settings(initial_capital=100000, fee_bps=0, slippage_bps=0)
    r = run(s, cs, st)
    r["trades"][0]["events"]["ob"]["origin_ohlc"]["high"] += 10
    req = {
        "strategy": d,
        "settings": st.model_dump(),
        "data": {"source": "inline", "candles": [c.model_dump() for c in cs]},
    }
    assert audit_market(req, r, cs)["status"] == "FAIL"
