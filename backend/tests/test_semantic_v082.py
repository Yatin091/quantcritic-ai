import copy
import json
import pytest
from pathlib import Path
from fastapi.testclient import TestClient
from app import agent, intelligence as i
from app.semantic_audit import audit, preflight, assert_consistent, RequirementMismatch
from app.main import app
from app.interpretation_benchmark import run_suite


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("QUANTCRITIC_MEMORY_DB", str(tmp_path / "memory.db"))


def baseline():
    return i.local_strategy(i.LOCAL_EMA)


def no_provider(*args):
    raise AssertionError("No provider expected")


def test_complete_local_report():
    r = i.parse_adaptive(i.LOCAL_EMA, no_provider)
    a = r["interpretation_report"]
    assert a["mismatched"] == 0 and a["matched"] >= 10 and a["status"] == "checked"
    assert any(c["field"] == "RSI 14 crosses above 40" for c in a["checks"])


def test_unknown_not_certified():
    assert audit("unfamiliar narrative", baseline())["status"] == "manual_review"


def test_equivalent_percentage_target():
    s = baseline()
    s["risk"]["take_profit"] = {"type": "percent", "value": 1.5}
    assert audit(i.LOCAL_EMA, s)["mismatched"] == 0


def test_wrong_account_risk_not_stop_risk():
    s = baseline()
    s["risk"]["account_risk_percent"] = 0.5
    assert any(
        c["field"] == "Account risk (%)" and c["status"] == "mismatch"
        for c in audit(i.LOCAL_EMA, s)["checks"]
    )


def test_stop_and_target_mismatch_repaired(monkeypatch):
    good = baseline()
    bad = copy.deepcopy(good)
    bad["risk"]["stop_loss"]["value"] = 1.0
    bad["risk"]["take_profit"]["value"] = 2
    prompts = []
    responses = iter([bad, good])

    def ask(prompt):
        prompts.append(prompt)
        return agent._draft_example(next(responses))

    monkeypatch.setattr(agent, "ask_gemini", ask)
    r = agent.parse_strategy(i.LOCAL_EMA)
    assert (
        len(prompts) == 2
        and "Initial SL (%)" in prompts[1]
        and "Final reward / risk (R)" in prompts[1]
    )
    assert r["interpretation_report"]["mismatched"] == 0


def test_wrong_entry_direction_repaired(monkeypatch):
    good = baseline()
    bad = copy.deepcopy(good)
    bad["entry"]["conditions"][1]["operator"] = "crosses_below"
    calls = []
    answers = iter([bad, good])
    monkeypatch.setattr(
        agent,
        "ask_gemini",
        lambda p: (calls.append(p), agent._draft_example(next(answers)))[1],
    )
    r = agent.parse_strategy(i.LOCAL_EMA)
    assert (
        len(calls) == 2
        and "RSI 14 crosses above 40" in calls[1]
        and r["strategy"]["entry"]["conditions"][1]["operator"] == "crosses_above"
    )


def test_repair_exhausted_no_draft(monkeypatch):
    bad = baseline()
    bad["risk"]["account_risk_percent"] = 2
    calls = []
    monkeypatch.setattr(
        agent, "ask_gemini", lambda p: (calls.append(p), agent._draft_example(bad))[1]
    )
    r = agent.parse_strategy(i.LOCAL_EMA)
    assert (
        len(calls) == 3
        and r["status"] == "clarification_required"
        and r["strategy"] is None
        and "Account risk" in r["questions"][0]
    )


def test_preflight_conflict_no_external_calls():
    r = i.parse_adaptive("Trade BTCUSDT. Stop loss 0.5%. Stop loss 1%.", no_provider)
    assert r["strategy"] is None and "Conflicting stop loss" in r["questions"][0]


def test_preflight_unsupported_no_external_calls():
    for t in [
        "Never trade on Mondays.",
        "Use martingale after a loss.",
        "Allow 2 simultaneous positions.",
        "Include funding payments.",
        "Use 3x leverage.",
        "Use tick-by-tick trailing stop.",
    ]:
        assert preflight(t), t
        assert i.parse_adaptive(t, no_provider)["strategy"] is None


def test_midnight_vs_noon_and_ticks():
    s = i.local_strategy(i.LOCAL_SCHEDULE)
    s["schedule"]["candle_open_time"] = "12:00"
    s["risk"]["stop_loss"]["value"] = 200
    a = audit(
        "Trade BTCUSDT on 5m. Identify candle opening at exactly 12:00 AM UTC. SL 2,000 points. TP 6,000 points. One point equals one Binance exchange price tick.",
        s,
    )
    assert {c["field"] for c in a["checks"] if c["status"] == "mismatch"} == {
        "Scheduled candle (UTC)",
        "Initial SL (points)",
    }


def test_bollinger_false_unsupported_repair(monkeypatch):
    text = (
        "Use BTCUSDT on 15m with Bollinger Bands (20,2). Stop loss 0.8%. Target 2.5R."
    )
    responses = iter(
        [
            {
                "status": "clarification_required",
                "questions": [
                    "Bollinger Bands are not currently supported. Replace the indicator?"
                ],
                "assumptions": [],
                "strategy": None,
            },
            agent._draft_example(agent.BOLLINGER_EXAMPLE),
        ]
    )
    prompts = []
    monkeypatch.setattr(
        agent, "ask_gemini", lambda p: (prompts.append(p), next(responses))[1]
    )
    r = agent.parse_strategy(text)
    assert (
        len(prompts) == 2
        and "Bollinger Bands are supported" in prompts[1]
        and r["status"] == "draft"
    )


def test_genuine_clarification_not_repaired(monkeypatch):
    calls = []
    envelope = {
        "status": "clarification_required",
        "questions": ["Which Bollinger period and deviation?"],
        "assumptions": [],
        "strategy": None,
    }
    monkeypatch.setattr(agent, "ask_gemini", lambda p: (calls.append(p), envelope)[1])
    r = agent.parse_strategy("Trade Bollinger Bands.")
    assert len(calls) == 1 and r["strategy"] is None


def test_approval_without_learning_still_rechecks():
    c = TestClient(app)
    s = baseline()
    s["risk"]["stop_loss"]["value"] = 1
    r = c.post(
        "/api/intelligence/approve",
        json={"text": i.LOCAL_EMA, "strategy": s, "learn": False, "confirmed": True},
    )
    assert r.status_code == 422 and "Initial SL (%)" in r.json()["detail"]
    assert i.stats()["active_examples"] == 0


def test_approval_and_memory_return_audit():
    c = TestClient(app)
    r = c.post(
        "/api/intelligence/approve",
        json={
            "text": i.LOCAL_EMA,
            "strategy": baseline(),
            "learn": True,
            "confirmed": True,
        },
    )
    assert r.status_code == 200 and r.json()["interpretation_report"]["matched"] > 0
    d = i.parse_adaptive(i.LOCAL_EMA, no_provider)
    assert (
        d["intelligence"]["source"] == "approved_memory"
        and d["interpretation_report"]["mismatched"] == 0
    )


def test_bad_memory_never_promoted():
    s = baseline()
    s["risk"]["account_risk_percent"] = 2
    with pytest.raises(RequirementMismatch):
        i.remember(i.LOCAL_EMA, s, True)
    assert i.stats()["active_examples"] == 0


def test_benchmark_20_cases():
    r = run_suite()
    assert r["passed"] == r["total"] == 20, [x for x in r["rows"] if not x["passed"]]
    assert r["groups"] == {
        "local": {"passed": 8, "total": 8},
        "provider": {"passed": 8, "total": 8},
        "guardrail": {"passed": 4, "total": 4},
    }


def test_negative_martingale_instruction_not_blocked():
    assert not preflight(
        "Do not use martingale. Never use 3x leverage. No funding payments."
    )


def test_execution_ledger_audit_and_tampering():
    from app.execution_audit import audit_ledger
    from app.market_data import fetch
    from app.backtester import run
    from app.analytics import summarize
    from app.schemas import BacktestRequest

    root = Path(__file__).resolve().parents[1]
    for name in ["managed_bollinger_demo", "scheduled_demo"]:
        req = json.loads((root / "examples" / f"{name}.json").read_text())
        req["data"]["count"] = 1500
        q = BacktestRequest.model_validate(req)
        r = run(q.strategy, fetch(q.strategy.market, q.data), q.settings)
        r["metrics"] = summarize(r, q.strategy.market.timeframe)
        assert r["trades"]
        report = audit_ledger(q, r)
        assert report["status"] == "PASS", report["first_100_issues"]
        bad = copy.deepcopy(r)
        bad["trades"][0]["net_pnl"] += 100
        assert audit_ledger(q, bad)["status"] == "FAIL"


def test_false_risk_clarification_repaired(monkeypatch):
    good = baseline()
    q = {
        "status": "clarification_required",
        "questions": ["Should I use the 1% account risk or the 0.5% stop loss?"],
        "assumptions": [],
        "strategy": None,
    }
    answers = iter([q, agent._draft_example(good)])
    prompts = []
    monkeypatch.setattr(
        agent, "ask_gemini", lambda p: (prompts.append(p), next(answers))[1]
    )
    r = agent.parse_strategy(i.LOCAL_EMA)
    assert (
        len(prompts) == 2
        and "independent, not contradictory" in prompts[1]
        and r["status"] == "draft"
    )


def test_equivalent_crossover_pair():
    s = baseline()
    c = s["entry"]["conditions"][1]
    id = c["left"]
    s["entry"]["conditions"][1:] = [
        {"left": id + "[1]", "operator": "less_or_equal", "right": 40},
        {"left": id, "operator": "greater_than", "right": 40},
    ]
    assert audit(i.LOCAL_EMA, s)["mismatched"] == 0
