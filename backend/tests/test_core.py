import json
from pathlib import Path
import pytest
from pydantic import ValidationError
from fastapi.testclient import TestClient
from app.schemas import Strategy, Candle, Settings, BacktestRequest, EventStep
from app.price_action import Structure, Sequence
from app.backtester import run, evaluate
from app.market_data import demo, validate
from app.analytics import summarize
from app.agent import research, parse_strategy
from app.main import app

ROOT = Path(__file__).resolve().parents[1]


def fixture(name="ema"):
    return BacktestRequest.model_validate_json(
        (ROOT / "examples" / f"{name}.json").read_text()
    )


def candle(i, o, h, l, c):
    return Candle(timestamp=i * 900000, open=o, high=h, low=l, close=c, volume=1)


def basic(direction="long"):
    return Strategy.model_validate(
        {
            "name": "test",
            "direction": direction,
            "entry": {
                "conditions": [
                    {"left": "close", "operator": "greater_than", "right": 0}
                ]
            },
            "risk": {
                "stop_loss": {"type": "percent", "value": 1},
                "take_profit": {"type": "risk_reward", "value": 2},
            },
        }
    )


def test_unknown_indicator():
    d = fixture().strategy.model_dump()
    d["entry"]["conditions"][0]["left"] = "future"
    with pytest.raises(ValidationError):
        Strategy.model_validate(d)


def test_reference_forward_rejected():
    d = fixture("price_action").strategy.model_dump()
    d["sequence"][0]["event"] = "zone_retest"
    d["sequence"][0]["reference"] = "$gap.zone"
    with pytest.raises(ValidationError):
        Strategy.model_validate(d)


def test_invalid_candle():
    with pytest.raises(ValidationError):
        candle(0, 100, 99, 90, 100)


def test_gap_rejected():
    with pytest.raises(ValueError):
        validate(
            [candle(0, 100, 101, 99, 100), candle(2, 100, 101, 99, 100)], basic().market
        )


def test_pivot_confirmed_only_on_right_bar():
    s = Structure(1)
    assert ("swing_high", "bullish") not in s.update(candle(0, 100, 101, 99, 100))
    assert ("swing_high", "bullish") not in s.update(candle(1, 100, 110, 99, 105))
    assert (
        s.update(candle(2, 105, 106, 98, 100))[("swing_high", "bullish")]["level"]
        == 110
    )


def test_bullish_fvg_after_third_close():
    s = Structure(1)
    s.update(candle(0, 100, 101, 99, 100))
    s.update(candle(1, 100, 110, 99, 109))
    e = s.update(candle(2, 109, 112, 105, 111))
    assert e[("fvg", "bullish")]["zone"] == {"bottom": 101, "top": 105}


def test_sequence_expiry_and_reference():
    s = fixture("price_action").strategy
    m = Sequence(s)
    c = candle(0, 100, 101, 99, 100)
    assert (
        m.advance(
            0,
            c,
            {("liquidity_sweep", "bullish"): {"low": 99, "high": 101, "level": 100}},
        )
        is None
    )
    assert m.index == 1
    m.advance(16, c, {("choch", "bullish"): {"level": 103}})
    assert m.index == 0


def test_sequence_complete_and_invalidate():
    s = fixture("price_action").strategy
    m = Sequence(s)
    sweep = {("liquidity_sweep", "bullish"): {"low": 95, "high": 101, "level": 98}}
    m.advance(0, candle(0, 100, 101, 95, 100), sweep)
    m.advance(1, candle(1, 100, 101, 90, 94), {})
    assert m.index == 0
    m.advance(2, candle(2, 100, 101, 95, 100), sweep)
    m.advance(3, candle(3, 100, 105, 99, 104), {("choch", "bullish"): {"level": 103}})
    m.advance(
        4,
        candle(4, 104, 111, 103, 110),
        {("fvg", "bullish"): {"zone": {"bottom": 101, "top": 103}}},
    )
    ctx = m.advance(5, candle(5, 104, 106, 102, 105), {})
    assert ctx["sweep"]["low"] == 95 and ctx["gap"]["zone"]["top"] == 103


def test_next_open_and_stop_first():
    c = [candle(0, 100, 101, 99, 100), candle(1, 110, 114, 107, 111)]
    r = run(basic(), c, Settings(fee_bps=0, slippage_bps=0))
    t = r["trades"][0]
    assert (
        t["entry"] == 110
        and t["entry_bar"] == 1
        and t["exit_reason"] == "stop_ambiguous"
        and r["ambiguous_bars"] == 1
    )
    assert t["net_pnl"] == pytest.approx(-100)


def test_short_target():
    c = [candle(0, 100, 101, 99, 100), candle(1, 100, 100.5, 97, 98)]
    t = run(basic("short"), c, Settings(fee_bps=0, slippage_bps=0))["trades"][0]
    assert t["exit_reason"] == "target" and t["net_pnl"] == pytest.approx(200)


def test_fee_slippage_and_equity_reconcile():
    req = fixture()
    r = run(req.strategy, demo(req.strategy.market, 500), req.settings)
    assert sum(t["net_pnl"] for t in r["trades"]) == pytest.approx(
        r["final_capital"] - r["initial_capital"]
    )
    assert r["equity"][-1]["equity"] == pytest.approx(r["final_capital"])
    assert all(t["fees"] > 0 for t in r["trades"])


def test_not_unknown_is_not_signal():
    from app.schemas import ConditionGroup

    g = ConditionGroup.model_validate(
        {
            "mode": "not",
            "conditions": [{"left": "x", "operator": "greater_than", "right": 5}],
        }
    )
    assert evaluate(g, {"x": [float("nan")]}, 0) is None


def test_prefix_trade_invariance():
    req = fixture()
    candles = demo(req.strategy.market, 500)
    a = run(req.strategy, candles[:300], req.settings)
    b = run(req.strategy, candles, req.settings)
    assert [x for x in a["trades"] if x["exit_bar"] < 299] == [
        x for x in b["trades"] if x["exit_bar"] < 299
    ]


def test_real_price_action_fixture_executes():
    req = fixture("price_action")
    r = run(req.strategy, demo(req.strategy.market, req.data.count), req.settings)
    assert len(r["trades"]) > 0 and all(
        list(t["events"]) == ["sweep", "structure", "gap", "retest"]
        for t in r["trades"]
    )
    assert all(
        t["events"]["sweep"]["bar"]
        < t["events"]["structure"]["bar"]
        < t["events"]["gap"]["bar"]
        < t["events"]["retest"]["bar"]
        < t["entry_bar"]
        for t in r["trades"]
    )


def test_research_holdout():
    req = fixture()
    r = research(req)
    assert r["mode"] == "offline_rule_based"
    assert r["splits"] == {"development": 1800, "validation": 600, "holdout": 600}
    assert r["final_holdout"]["selected_only"]["total_trades"] >= 0


def test_api():
    client = TestClient(app)
    assert client.get("/health").status_code == 200
    assert client.get("/api/strategy/schema").status_code == 200
    req = fixture().model_dump(mode="json")
    req["data"]["count"] = 300
    response = client.post("/api/backtest", json=req)
    assert response.status_code == 200, response.text
    assert response.json()["synthetic"] is True
    req["strategy"]["entry"]["conditions"][0]["left"] = "bad"
    assert client.post("/api/backtest", json=req).status_code == 422


def test_mock_ai_parser(monkeypatch):
    import app.agent as agent

    monkeypatch.setattr(
        agent,
        "ask_gemini",
        lambda prompt: {
            "status": "draft",
            "questions": [],
            "assumptions": [],
            "strategy": fixture().strategy.model_dump(mode="json"),
        },
    )
    assert parse_strategy("test an EMA crossover")["requires_user_approval"] is True


def test_mock_ai_research(monkeypatch):
    import app.agent as agent

    monkeypatch.setattr(
        agent,
        "ask_gemini",
        lambda prompt: {
            "strategy": agent.candidate(fixture().strategy).model_dump(mode="json"),
            "rationale": "test filter",
        },
    )
    assert research(fixture(), True)["mode"] == "gemini"
