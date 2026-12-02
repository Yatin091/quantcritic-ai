import copy
import pytest
from app.schemas import Candle, EventStep, Strategy, Settings, BacktestRequest
from app.price_action import Structure, match
from app.multitimeframe import AdvancedStructure, MultiSequence, Timeline
from app.backtester import run
from app.market_audit import audit_market
from app.visual import visual_backtest
from app.schedule_days import requested_days, DAYS
from app.semantic_audit import preflight
from test_price_action_v094 import strategy as template, H


def bars(short=False):
    raw = [(100, 102, 99, 101), (101, 103, 100, 102)] * 7 + [
        (103, 120, 102, 104),
        (103, 104, 98, 100),
        (101, 113, 100, 112),
        (114, 115, 110, 114),
        (118, 119, 113, 117),
        (120, 123, 117, 122),
        (110, 114, 102, 112),
        (112, 124, 111, 123),
        (123, 125, 122, 124),
    ]
    if short:
        raw = [(300 - o, 300 - l, 300 - h, 300 - c) for o, h, l, c in raw]
    return [
        Candle(
            timestamp=i * H,
            open=o * 100,
            high=h * 100,
            low=l * 100,
            close=c * 100,
            volume=4,
        )
        for i, (o, h, l, c) in enumerate(raw)
    ]


def strategy(short=False, **ob):
    d = template().model_dump()
    d["direction"] = "short" if short else "long"
    side = d["direction"]
    d["sequence"] = d.pop("setups")[side]["sequence"]
    d["invalidation"] = None
    d["sequence"][0].update(ob_mode="structure_leg", **ob)
    return Strategy.model_validate(d)


@pytest.mark.parametrize("short", [False, True])
@pytest.mark.parametrize("need_gap", [False, True])
def test_leg_origin_survives_doji_and_pullback(short, need_gap):
    cs = bars(short)
    s = strategy(short, ob_require_fvg=need_gap)
    st = Settings(initial_capital=100000, fee_bps=0, slippage_bps=0)
    result = run(s, cs, st)
    assert len(result["trades"]) == 1
    t = result["trades"][0]
    ob = t["events"]["ob"]
    assert (
        ob["origin_timestamp"] == 15 * H
        and ob["impulse_timestamp"] == 16 * H
        and ob["break_timestamp"] == 19 * H
    )
    assert (
        ob["break_pivot_timestamp"] == 14 * H
        and ob["low"] == cs[15].low
        and ob["high"] == cs[15].high
    )
    assert t["signal_timestamp"] == 20 * H and t["entry_timestamp"] == 21 * H
    if need_gap:
        assert ob["gap_timestamp"] == 17 * H
    assert not run(s, cs[:19], st)["trades"]
    req = {
        "strategy": s.model_dump(),
        "settings": st.model_dump(),
        "data": {"source": "inline", "candles": [c.model_dump() for c in cs]},
    }
    assert audit_market(req, result, cs)["failed"] == 0
    bad = copy.deepcopy(result)
    bad["trades"][0]["events"]["ob"]["impulse_timestamp"] = 17 * H
    assert audit_market(req, bad, cs)["status"] == "FAIL"
    visual = visual_backtest(BacktestRequest.model_validate(req))
    assert "liquidity_pools" not in visual["trade_evidence"]
    assert any(
        m["label"] == "OB impulse candle" and m["timestamp"] == 16 * H
        for m in visual["trade_evidence"]["annotations"][0]
    )


def test_legacy_rule_not_silently_changed():
    d = strategy().model_dump()
    d["sequence"][0]["ob_mode"] = "confirmed_impulse"
    assert not run(
        Strategy.model_validate(d), bars(), Settings(initial_capital=100000)
    )["trades"]
    assert run(strategy(), bars(), Settings(initial_capital=100000))["trades"]


@pytest.mark.parametrize("short", [False, True])
def test_confirmed_gap_geometry_and_minimum(short):
    direction = "bearish" if short else "bullish"

    def candles(raw):
        if short:
            raw = [(300 - o, 300 - l, 300 - h, 300 - c) for o, h, l, c in raw]
        return [
            Candle(timestamp=i * H, open=o, high=h, low=l, close=c, volume=1)
            for i, (o, h, l, c) in enumerate(raw)
        ]

    step = EventStep(
        id="gap", event="fvg", direction=direction, fvg_mode="confirmed_gap"
    )
    for directional in (True, False):
        cs = candles(
            [
                (100, 101, 99, 100),
                (102, 110, 101, 109) if directional else (109, 110, 101, 102),
                (109, 112, 105, 111),
            ]
        )
        state = Structure(1)
        events = [state.update(c) for c in cs]
        assert not match(step, events[1], cs[1], {})
        gap = match(step, events[2], cs[2], {})
        assert bool(gap) == directional
        if gap:
            assert gap["high"] - gap["low"] == 4 and gap["middle_timestamp"] == H
            assert not match(
                step.model_copy(update={"min_gap_percent": 20}), events[2], cs[2], {}
            )
        else:
            assert match(
                step.model_copy(update={"fvg_mode": "legacy"}), events[2], cs[2], {}
            )


def test_gap_invalidates_before_retest_and_first_touch_before_later_stage():
    d = strategy().model_dump()
    d["sequence"] = [
        {"id": "gap", "event": "fvg", "fvg_mode": "confirmed_gap"},
        {
            "id": "ret",
            "event": "zone_retest",
            "reference": "$gap.zone",
            "confirmation": "touch",
        },
    ]
    s = Strategy.model_validate(d)
    seq = MultiSequence(s)
    state = Structure(1)
    raw = [
        (100, 101, 99, 100),
        (102, 110, 101, 109),
        (109, 112, 105, 111),
        (106, 107, 99, 100),
        (102, 108, 101, 107),
    ]
    cs = [
        Candle(timestamp=i * H, open=o, high=h, low=l, close=c, volume=1)
        for i, (o, h, l, c) in enumerate(raw)
    ]
    for i, c in enumerate(cs):
        assert seq.advance(i, c, {"1h": (c, state.update(c))}) is None
    assert seq.index == 0
    d["sequence"].insert(1, {"id": "break", "event": "bos"})
    d["sequence"][2]["first_touch_only"] = True
    seq = MultiSequence(Strategy.model_validate(d))
    state = Structure(1)
    for i, c in enumerate(cs[:3]):
        assert seq.advance(i, c, {"1h": (c, state.update(c))}) is None
    # An earlier valid touch with no break yet must consume the requested first retest.
    c = Candle(timestamp=3 * H, open=106, high=108, low=103, close=107, volume=1)
    assert seq.advance(3, c, {"1h": (c, {})}) is None and seq.index == 0


def test_mtf_leg_only_available_after_hour_close():
    s = strategy()
    d = s.model_dump()
    d["market"]["timeframe"] = "15m"
    d["sequence"][0]["timeframe"] = "1h"
    d["sequence"][1]["timeframe"] = "15m"
    s = Strategy.model_validate(d)
    cs = []
    for bar in bars():
        for k in range(4):
            price = bar.close
            cs.append(
                Candle(
                    timestamp=bar.timestamp + k * H // 4,
                    open=bar.open if k == 0 else price,
                    high=bar.high if k == 0 else price,
                    low=bar.low if k == 0 else price,
                    close=price,
                    volume=1,
                )
            )
    result = run(s, cs, Settings(initial_capital=100000, fee_bps=0, slippage_bps=0))
    t = result["trades"][0]
    assert (
        t["events"]["ob"]["origin_timestamp"] == 15 * H
        and t["events"]["ob"]["close_timestamp"] == 20 * H
    )
    assert t["signal_timestamp"] == 20 * H and t["entry_timestamp"] == 20 * H + H // 4
    st = Settings(initial_capital=100000, fee_bps=0, slippage_bps=0)
    req = {
        "strategy": d,
        "settings": st.model_dump(),
        "data": {"source": "inline", "candles": [x.model_dump() for x in cs]},
    }
    assert audit_market(req, result, cs)["failed"] == 0


@pytest.mark.parametrize(
    "text",
    [
        "Trade only Monday to Friday (UTC).",
        "Trade only on Mon–Fri (UTC).",
        "Allow new trade entries only on Monday, Tuesday, Wednesday, Thursday and Friday in UTC.",
    ],
)
def test_weekday_range(text):
    assert requested_days(text) == [DAYS[:5]] and not preflight(text)


def test_new_gemini_ob_default_and_explicit_legacy(monkeypatch, tmp_path):
    from app import agent

    monkeypatch.setenv("QUANTCRITIC_MEMORY_DB", str(tmp_path / "memory.db"))
    raw = template().model_dump(mode="json")
    for setup in raw["setups"].values():
        setup["sequence"][0].pop("ob_mode")
    monkeypatch.setattr(
        agent,
        "ask_gemini",
        lambda _: dict(
            status="draft", questions=[], assumptions=[], strategy=copy.deepcopy(raw)
        ),
    )
    text = "Trade ETHUSDT on 1h. Both directions. Stop loss 200 USDT price points. Target 1000 USDT price points. Account risk $100. Wick at least 50%."
    out = agent.parse_strategy(text)
    assert out["status"] == "draft" and all(
        s["sequence"][0]["ob_mode"] == "legacy"
        for s in out["strategy"]["setups"].values()
    )
    assert any("Legacy OB" in note for note in out["assumptions"])
    for setup in raw["setups"].values():
        setup["sequence"][0]["ob_mode"] = "confirmed_impulse"
    out = agent.parse_strategy(text)
    assert all(
        s["sequence"][0]["ob_mode"] == "confirmed_impulse"
        for s in out["strategy"]["setups"].values()
    )
