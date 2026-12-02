import copy
from pathlib import Path
import pytest
from app import agent
from app.schemas import Strategy, BacktestRequest

ROOT = Path(__file__).resolve().parents[1]


def fixture():
    return BacktestRequest.model_validate_json((ROOT / "examples/ema.json").read_text())


def envelope(strategy):
    return {"status": "draft", "questions": [], "assumptions": [], "strategy": strategy}


def test_example_valid():
    Strategy.model_validate(agent.PRICE_ACTION_EXAMPLE)


def test_repair_unexpected_event_reference(monkeypatch):
    good = copy.deepcopy(agent.PRICE_ACTION_EXAMPLE)
    bad = copy.deepcopy(good)
    bad["sequence"][1]["reference"] = "$sweep.low"
    responses = iter([envelope(bad), envelope(good)])
    prompts = []

    def ask(prompt):
        prompts.append(prompt)
        return next(responses)

    monkeypatch.setattr(agent, "ask_gemini", ask)
    result = agent.parse_strategy("test price action sequence")
    assert len(prompts) == 2 and "unexpected event reference" in prompts[1]
    assert result["strategy"]["sequence"][1]["reference"] is None
    assert result["strategy"]["sequence"][3]["reference"] == "$gap.zone"


def test_repair_bad_critic_reference(monkeypatch):
    req = fixture()
    good = agent.candidate(req.strategy).model_dump(mode="json")
    bad = copy.deepcopy(good)
    bad["invalidation"] = {"condition": "close_below", "reference": "swing_low"}
    responses = iter(
        [
            {"strategy": bad, "rationale": "test"},
            {"strategy": good, "rationale": "test filter"},
        ]
    )
    prompts = []

    def ask(prompt):
        prompts.append(prompt)
        return next(responses)

    monkeypatch.setattr(agent, "ask_gemini", ask)
    result = agent.research(req, True)
    assert result["mode"] == "gemini" and len(prompts) == 2
    assert "invalid event reference" in prompts[1]
    assert result["proposal"]["strategy"]["invalidation"] is None


def test_critic_preserves_risk(monkeypatch):
    original = fixture().strategy
    bad = agent.candidate(original).model_dump(mode="json")
    bad["risk"]["account_risk_percent"] = 2
    monkeypatch.setattr(
        agent,
        "ask_gemini",
        lambda prompt: {"strategy": bad, "rationale": "bad risk change"},
    )
    with pytest.raises(agent.AIOutputError):
        agent._propose_variant(original, {}, [])


def test_repair_exhaustion(monkeypatch):
    prompts = []

    def ask(prompt):
        prompts.append(prompt)
        return envelope({"name": "broken"})

    monkeypatch.setattr(agent, "ask_gemini", ask)
    with pytest.raises(agent.AIOutputError, match="No invalid strategy was executed"):
        agent.parse_strategy("test strategy")
    assert len(prompts) == agent.MAX_GENERATIONS


def test_provider_error_not_semantic_retried(monkeypatch):
    prompts = []

    def ask(prompt):
        prompts.append(prompt)
        raise RuntimeError("provider unavailable")

    monkeypatch.setattr(agent, "ask_gemini", ask)
    with pytest.raises(RuntimeError, match="provider unavailable"):
        agent.parse_strategy("test strategy")
    assert len(prompts) == 1


def test_clarification_passes(monkeypatch):
    monkeypatch.setattr(
        agent,
        "ask_gemini",
        lambda prompt: {
            "status": "clarification_required",
            "questions": ["Which stop?"],
            "assumptions": [],
            "strategy": None,
        },
    )
    assert agent.parse_strategy("test strategy")["strategy"] is None
