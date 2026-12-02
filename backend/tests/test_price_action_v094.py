import pytest
from pydantic import ValidationError
from app.schemas import Strategy, Candle, Settings, EventStep, BacktestRequest
from app.price_action import wick_rejection, Structure
from app.backtester import run
from app.execution_audit import audit_ledger
from app.research_v4 import build_variant, FilterSpec
from app.semantic_audit import assert_consistent, RequirementMismatch
from app import agent

H = 3600000


def c(i, o, h, l, cl):
    return Candle(timestamp=i * H, open=o, high=h, low=l, close=cl, volume=1)


def strategy(**kw):
    def setup(side):
        bullish = side == "long"
        d = "bullish" if bullish else "bearish"
        return {
            "sequence": [
                {
                    "id": "ob",
                    "event": "order_block",
                    "direction": d,
                    "min_displacement_ratio": 1.5,
                },
                {
                    "id": "ret",
                    "event": "zone_retest",
                    "direction": d,
                    "reference": "$ob.zone",
                    "confirmation": "wick_rejection",
                    "wick_fraction": 0.5,
                    "within_bars": 20,
                    "first_touch_only": True,
                },
            ],
            "invalidation": {
                "reference": "$ob.low" if bullish else "$ob.high",
                "condition": "close_below" if bullish else "close_above",
            },
        }

    return Strategy.model_validate(
        {
            "name": "OB 50% wick both sides",
            "market": {"symbol": "ETHUSDT", "timeframe": "1h"},
            "direction": "both",
            "swing_length": 1,
            "setups": {"long": setup("long"), "short": setup("short")},
            "risk": {
                "account_risk_percent": None,
                "account_risk_usdt": 100,
                "stop_loss": {"type": "price_distance", "value": 200},
                "take_profit": {"type": "price_distance", "value": 1000},
            },
            **kw,
        }
    )


def bars(short=False, failed=False):
    # Warm-up then previously confirmed high, bearish origin, strong close through swing,
    # then retest on following completed candle. Prices scaled x100.
    raw = [(100, 102, 99, 101), (101, 103, 100, 102)] * 7 + [
        (103, 105, 102, 104),
        (103, 104, 99, 100),
        (102, 111, 101, 110),
        (108, 110, 100, 109) if not failed else (108, 109, 103, 104),
        (109, 121, 108, 120),
        (120, 122, 119, 121),
    ]
    if short:
        raw = [(220 - o, 220 - l, 220 - h, 220 - cl) for o, h, l, cl in raw]
    return [
        c(i, 100 * o, 100 * h, 100 * l, 100 * cl) for i, (o, h, l, cl) in enumerate(raw)
    ]


@pytest.mark.parametrize("short", [False, True])
def test_ob_execution(short):
    s = strategy()
    xs = bars(short)
    r = run(s, xs, Settings(initial_capital=100000, fee_bps=0, slippage_bps=0))
    assert len(r["trades"]) == 1
    t = r["trades"][0]
    side = -1 if short else 1
    assert t["direction"] == ("short" if short else "long")
    assert t["signal_timestamp"] == 17 * H and t["entry_timestamp"] == 18 * H
    assert t["events"]["ob"]["origin_timestamp"] == 15 * H
    assert (
        side * (t["entry"] - t["stop"]) == 200
        and side * (t["target"] - t["entry"]) == 1000
    )
    assert t["quantity"] == pytest.approx(0.5) and t["planned_risk"] == pytest.approx(
        100
    )
    assert t["exit_reason"] == "target" and t["net_pnl"] == pytest.approx(500)
    req = {
        "strategy": s.model_dump(),
        "settings": {"initial_capital": 100000, "fee_bps": 0, "slippage_bps": 0},
    }
    assert audit_ledger(req, r)["status"] == "PASS"


def test_rejected_first_touch_and_future():
    s = strategy()
    xs = bars()
    assert run(s, xs[:17], Settings())["trades"] == []
    assert run(s, bars(failed=True), Settings())["trades"] == []


def test_wick_exact_boundary():
    assert wick_rejection(c(0, 105, 110, 100, 109), "bullish", 0.5)
    assert not wick_rejection(c(0, 104.99, 110, 100, 109), "bullish", 0.5)
    assert wick_rejection(c(0, 105, 110, 100, 101), "bearish", 0.5)
    assert not wick_rejection(c(0, 100, 100, 100, 100), "bullish", 0.5)


@pytest.mark.parametrize(
    "unit,size,dist",
    [("fixed_points", 1, 200), ("fixed_points", 0.01, 2), ("fixed_pips", 0.1, 20)],
)
def test_distance_units(unit, size, dist):
    d = strategy().model_dump()
    r = d["risk"]
    r["stop_loss"] = {"type": unit, "value": 200}
    r["take_profit"] = {"type": "risk_reward", "value": 5}
    if unit == "fixed_points":
        r.update(point_size_source="manual", point_size=size)
    else:
        r["pip_size"] = size
    # Remove adverse opening wick to keep narrow stops valid; check placement regardless exit.
    t = run(
        Strategy.model_validate(d),
        bars(),
        Settings(initial_capital=100000, fee_bps=0, slippage_bps=0),
    )["trades"][0]
    assert t["entry"] - t["stop"] == pytest.approx(dist)
    assert t["target"] - t["entry"] == pytest.approx(5 * dist)


def test_cash_budget_costs_and_cap():
    t = run(
        strategy(), bars(), Settings(initial_capital=100000, fee_bps=4, slippage_bps=2)
    )["trades"][0]
    assert 0 < t["quantity"] < 0.5 and t["planned_risk"] == pytest.approx(100)
    t = run(
        strategy(), bars(), Settings(initial_capital=1000, fee_bps=4, slippage_bps=2)
    )["trades"][0]
    assert t["quantity"] * t["entry"] <= 1000 and t["planned_risk"] < 100


@pytest.mark.parametrize("short", [False, True])
def test_signal_candle_stop(short):
    d = strategy().model_dump()
    d["risk"]["stop_loss"] = {"type": "signal_candle"}
    d["risk"]["take_profit"] = {"type": "risk_reward", "value": 2}
    xs = bars(short)
    t = run(
        Strategy.model_validate(d),
        xs,
        Settings(initial_capital=100000, fee_bps=0, slippage_bps=0),
    )["trades"][0]
    assert t["stop"] == (xs[17].high if short else xs[17].low)


@pytest.mark.parametrize(
    "start,end,expected",
    [("18:00", "19:00", 1), ("17:00", "18:00", 0), ("23:00", "02:00", 0)],
)
def test_session_entry_open(start, end, expected):
    s = strategy(trading_window={"timezone": "UTC", "start": start, "end": end})
    assert len(run(s, bars(), Settings())["trades"]) == expected


def test_fvg_edges_and_pivots():
    st = Structure(1)
    st.update(c(0, 100, 101, 99, 100))
    st.update(c(1, 100, 110, 99, 109))
    v = st.update(c(2, 109, 112, 105, 111))[("fvg", "bullish")]
    assert v["low"] == 101 and v["high"] == 105


def test_risk_validation_and_research_side_filters():
    d = strategy().model_dump()
    d["risk"]["account_risk_percent"] = 1
    with pytest.raises(ValidationError):
        Strategy.model_validate(d)
    d = strategy().model_dump()
    d["risk"]["stop_loss"] = {"type": "fixed_pips", "value": 20}
    with pytest.raises(ValidationError):
        Strategy.model_validate(d)
    s = strategy()
    v = build_variant(
        s,
        FilterSpec(
            indicator="EMA", period=20, operator="greater_than", rationale="test"
        ),
    )
    assert (
        v.setups == s.setups
        and v.risk == s.risk
        and v.entries.long.conditions[0].operator == "greater_than"
        and v.entries.short.conditions[0].operator == "less_than"
    )


def test_explicit_semantic_check():
    s = strategy()
    prompt = "Trade ETHUSDT on 1h. Both directions. Stop loss 200 USDT price points. Target 1000 USDT price points. Account risk $100. Wick at least 50%."
    assert assert_consistent(prompt, s.model_dump())["mismatched"] == 0
    with pytest.raises(RequirementMismatch):
        assert_consistent(prompt.replace("200 USDT", "300 USDT"), s.model_dump())


def test_parser_new_contract(monkeypatch, tmp_path):
    monkeypatch.setenv("QUANTCRITIC_DB", str(tmp_path / "memory.db"))
    s = strategy()
    captured = []

    def fake(prompt):
        captured.append(prompt)
        return {
            "status": "draft",
            "questions": [],
            "assumptions": [],
            "strategy": s.model_dump(mode="json"),
        }

    monkeypatch.setattr(agent, "ask_gemini", fake)
    r = agent.parse_strategy(
        "Trade ETHUSDT on 1h. Both directions. Stop loss 200 USDT price points. Target 1000 USDT price points. Account risk $100. Wick at least 50%."
    )
    assert r["status"] == "draft" and "V0.9.4 PRICE ACTION" in captured[0]


def test_scheduled_pip_distances():
    s = Strategy.model_validate(
        {
            "name": "Scheduled pips",
            "market": {"symbol": "ETHUSDT", "timeframe": "1h"},
            "direction": "dynamic",
            "schedule": {"candle_open_time": "00:00"},
            "risk": {
                "account_risk_percent": None,
                "account_risk_usdt": 100,
                "pip_size": 0.1,
                "stop_loss": {"type": "fixed_pips", "value": 200},
                "take_profit": {"type": "fixed_pips", "value": 1000},
            },
        }
    )
    xs = [c(0, 100, 102, 99, 101), c(1, 101, 202, 100, 201), c(2, 201, 202, 200, 201)]
    t = run(s, xs, Settings(initial_capital=10000, fee_bps=0, slippage_bps=0))[
        "trades"
    ][0]
    assert t["stop"] == 81 and t["target"] == 201 and t["quantity"] == 5


def test_session_and_research_pipeline():
    from app.research_v4 import research_v4, ResearchOptions

    req = BacktestRequest(
        strategy=strategy(), data={"source": "demo", "count": 200}, settings=Settings()
    )
    r = research_v4(
        req, False, ResearchOptions(experiments=2, folds=2, simulations=100)
    )
    assert r["experiments"][0]["strategy"]["setups"] is not None
    assert r["final_holdout"]["selected_only"] is not None
