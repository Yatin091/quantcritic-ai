import copy, json
from pathlib import Path
import pytest
from app.schemas import Strategy, Candle, BacktestRequest
from app.multitimeframe import MultiSequence, Timeline
from app.semantic_audit import assert_consistent, RequirementMismatch
from app.price_action_research import candidates
from app.research_v4 import evidence_ranking, ResearchOptions
from app import research_analyst

ROOT = Path(__file__).resolve().parents[1]


def request():
    return BacktestRequest.model_validate_json(
        (ROOT / "examples/ob_mtf_2y_api.json").read_text()
    )


def strategy():
    return request().strategy


def candle(t, o, h, l, c):
    return Candle(timestamp=t, open=o, high=h, low=l, close=c, volume=1)


def test_confirmed_invalidation_only():
    s = strategy()
    setup = s.setups.long

    def seq(inv):
        return MultiSequence(
            s.model_copy(
                update={
                    "setups": None,
                    "direction": "long",
                    "sequence": setup.sequence,
                    "invalidation": inv,
                }
            )
        )

    def seed(x):
        x.index = 1
        x.context = {
            "ob": {"low": 100, "high": 110, "zone": {"bottom": 100, "top": 110}}
        }
        x.last_close = 3600000

    a = seq(setup.invalidation)
    b = seq(setup.invalidation.model_copy(update={"timeframe": None}))
    seed(a)
    seed(b)
    c = candle(3600000, 105, 106, 90, 95)
    for x in [a, b]:
        x.advance(4, c, {"15m": (c, {})})
    assert a.index == 1 and b.index == 0
    # Higher-timeframe close below the zone cancels, even without new structure event.
    c = candle(6300000, 95, 100, 90, 96)
    h = candle(3600000, 105, 108, 90, 96)
    a.advance(7, c, {"15m": (c, {}), "1h": (h, {})})
    assert a.index == 0


def test_mtf_guard_and_timeline():
    d = strategy().model_dump()
    s = Strategy.model_validate(d)
    assert s.market.timeframe == "15m" and s.setups.long.invalidation.timeframe == "1h"
    text = "Invalidate bullish Order Blocks when a confirmed 1-hour candle closes below the zone low."
    assert assert_consistent(text, d)["mismatched"] == 0
    d["setups"]["long"]["invalidation"]["timeframe"] = None
    with pytest.raises(RequirementMismatch):
        assert_consistent(text, d)
    d["setups"]["long"]["invalidation"]["timeframe"] = "5m"
    with pytest.raises(ValueError):
        Strategy.model_validate(d)


def test_mutations_protected_and_distinct():
    s = strategy()
    xs = candidates(s, {"trades": 10, "stop_inside_signal": 8})
    assert len(xs) == 5
    assert len({x.model_dump_json() for x, _ in xs}) == 5
    for x, m in xs:
        assert (
            x.market == s.market
            and x.direction == s.direction
            and x.execution == s.execution
        )
        assert (
            x.risk.account_risk_usdt == s.risk.account_risk_usdt
            and x.risk.max_notional_multiple == s.risk.max_notional_multiple
        )
        assert x.setups.long.invalidation == s.setups.long.invalidation
        assert m["indicator"] == "PRICE_ACTION"
    assert (
        xs[0][0].risk.stop_loss.type == "signal_candle"
        and xs[0][0].risk.take_profit == s.risk.take_profit
    )


def test_zero_trade_rank():
    def m(n, r):
        return {"total_trades": n, "net_return_pct": r, "max_drawdown_pct": 1}

    assert evidence_ranking(
        {"original": m(4, -2), "zero": m(0, 0), "two": m(2, -1)}, 20, "original"
    ) == ["original", "two", "zero"]


def test_bounded_research(monkeypatch, tmp_path):
    monkeypatch.setenv("QUANTCRITIC_RESEARCH_DB", str(tmp_path / "research.db"))
    d = request().model_dump()
    d["data"] = {"source": "demo", "count": 400}
    req = BacktestRequest.model_validate(d)
    r = research_analyst.research_v9(
        req,
        False,
        ResearchOptions(experiments=3, folds=2, simulations=100, min_trades=20),
    )
    assert (
        len(r["experiments"]) == 4
        and r["hypothesis_screening"]["price_action_experiments"] >= 1
    )
    assert len({e["hypothesis"]["family"] for e in r["experiments"][1:]}) == 3
    assert r["ranking"][0] == r["selection"]["selected_id"]
    assert (
        r["sensitivity"]["strategy_id"] == r["selection"]["selected_id"]
        and not r["sensitivity"]["neighbors"]
    )
    assert r["analyst"]["selection_locked_before_holdout"]
    json.dumps(r, allow_nan=False)
