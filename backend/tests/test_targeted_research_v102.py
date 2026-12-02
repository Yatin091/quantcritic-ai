import json
from pathlib import Path
import pytest
from app.schemas import BacktestRequest
from app import targeted_research as tr
from app.research_v4 import ResearchOptions
from app.research_analyst import research_v9

ROOT = Path(__file__).resolve().parents[1]


def req(name):
    d = json.loads((ROOT / "examples" / f"{name}.json").read_text())
    d["data"] = {"source": "demo", "count": 1200}
    return BacktestRequest.model_validate(d)


def metrics(n=50):
    return {
        "total_trades": n,
        "net_profit": -300,
        "total_fees": 400,
        "net_return_pct": -3,
        "max_drawdown_pct": 10,
    }


@pytest.mark.parametrize(
    "name,family",
    [
        ("ema", "indicator"),
        ("macd_sma_demo", "indicator"),
        ("ob_structure_leg_2y_api", "setup"),
        ("price_action", "setup"),
    ],
)
def test_diverse_validated_candidates_preserve_protected_fields(name, family):
    s = req(name).strategy
    original = s.model_dump_json()
    pool = tr.menu(s, metrics(), {"trades": 50, "losing_exit_counts": {"stop": 30}})
    assert pool and family in {m["family"] for _, m in pool[:3]}
    assert len({m["family"] for _, m in pool[:3]}) == min(
        3, len({m["family"] for _, m in pool})
    )
    keys = set()
    for c, m in pool:
        assert (
            c.market,
            c.direction,
            c.execution,
            c.allowed_weekdays,
            c.trading_window,
            c.max_trades_per_day,
            c.schedule,
        ) == (
            s.market,
            s.direction,
            s.execution,
            s.allowed_weekdays,
            s.trading_window,
            s.max_trades_per_day,
            s.schedule,
        )
        for field in (
            "sizing_policy",
            "account_risk_percent",
            "account_risk_usdt",
            "fixed_quantity",
            "max_notional_multiple",
            "exit_management",
        ):
            assert getattr(c.risk, field) == getattr(s.risk, field)
        assert c.invalidation == s.invalidation and [
            x.timeframe for x in c.all_steps()
        ] == [x.timeframe for x in s.all_steps()]
        key = c.model_dump_json(exclude={"name"})
        assert key not in keys
        keys.add(key)
        assert m["conditions"] and m["rationale"]
    assert s.model_dump_json() == original


def test_stop_losses_prioritize_wider_stop():
    s = req("ema").strategy
    pool = tr.menu(s, metrics(), {"trades": 50, "losing_exit_counts": {"stop": 30}})
    assert pool[0][1]["kind"] == "wider_stop"
    assert pool[0][0].risk.stop_loss.value > s.risk.stop_loss.value
    p = tr.menu(s, metrics(), {"trades": 50, "losing_exit_counts": {"stop": 0}})
    assert p[0][1]["kind"] != "wider_stop"


def test_sparse_setup_experiment_changes_retest_window_not_timeframe():
    s = req("ob_structure_leg_2y_api").strategy
    p = tr.menu(s, metrics(2), {"trades": 2})
    candidate, meta = next((c, m) for c, m in p if m["kind"] == "retest_window")
    a = [x for x in s.all_steps() if x.event == "zone_retest"]
    b = [x for x in candidate.all_steps() if x.event == "zone_retest"]
    assert all(
        y.within_bars > x.within_bars and x.timeframe == y.timeframe
        for x, y in zip(a, b)
    )


def test_provider_ranks_ids_only(monkeypatch):
    from app import agent

    s = req("ema").strategy
    prompts = []

    def valid(p):
        prompts.append(p)
        return {"ids": ["0", "1"]}

    monkeypatch.setattr(agent, "ask_gemini", valid)
    choices, source, warn = tr.propose(s, metrics(), {"trades": 50}, 2, True)
    assert source == "gemini_targeted" and len(choices) == 2 and warn is None
    assert "Development:" in prompts[0] and "final_holdout" not in prompts[0]
    monkeypatch.setattr(agent, "ask_gemini", lambda p: {"ids": ["0", "0"]})
    choices, source, warn = tr.propose(s, metrics(), {"trades": 50}, 2, True)
    assert source == "targeted_controlled_fallback" and warn and len(choices) == 2


def test_follow_up_keeps_parent_change():
    s = req("ema").strategy
    parent = tr.menu(s, metrics(), {"trades": 50, "losing_exit_counts": {"stop": 30}})[
        0
    ][0]
    result = tr.follow_up(
        s,
        {"original": s, "v": parent},
        {"original": metrics(), "v": {**metrics(), "net_return_pct": 1}},
        20,
    )
    assert result is not None
    child, meta = result
    assert child.risk.stop_loss == parent.risk.stop_loss and meta["parent_id"] == "v"


def test_research_integrated_no_holdout_feedback(monkeypatch):
    from app import research_v4 as v4

    monkeypatch.setenv("QUANTCRITIC_RESEARCH_MEMORY", "0")
    q = req("macd_sma_demo")
    orig = v4.run
    calls = []

    def capture(s, c, settings, trade_start=0):
        calls.append((len(c), trade_start))
        return orig(s, c, settings, trade_start=trade_start)

    monkeypatch.setattr(v4, "run", capture)
    out = research_v9(
        q, False, ResearchOptions(experiments=6, folds=2, simulations=100)
    )
    assert (
        out["proposal_source"] == "targeted_controlled" and len(out["experiments"]) <= 7
    )
    first = next(i for i, (n, _) in enumerate(calls) if n == 1200)
    assert all(n <= 960 for n, _ in calls[:first]) and all(
        (n, a) == (1200, 960) for n, a in calls[first:]
    )
    assert (
        out["analyst"]["selection_locked_before_holdout"]
        and out["presentation_version"] == "1.0.2"
    )
    json.dumps(out, allow_nan=False)


def test_scheduled_fallback_has_time_and_exit_hypotheses():
    from app.scheduled_research import propose

    s = req("scheduled_demo").strategy
    options, source, warn = propose(
        s, metrics(), [], 3, False, {"trades": 50, "losing_exit_counts": {"stop": 30}}
    )
    assert source == "scheduled_controlled" and warn is None
    assert options[0][1]["kind"] == "wider_stop" and any(
        m["kind"] == "schedule_time" for _, m in options
    )
    assert all(
        c.risk.exit_management == s.risk.exit_management
        and c.effective_weekdays() == s.effective_weekdays()
        for c, _ in options
    )
