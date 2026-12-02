import copy
import pytest
from app import agent
from app.schemas import Strategy

USER_TEXT = (
    "Trade BTCUSDT long only. Require bullish break-based market structure on 4H, "
    "sell-side sweep on 15m, then 5m CHoCH, FVG and retest. Stop 0.1 percent below swept low. Target 3R."
)


def test_mtf_prompt_example_valid():
    s = Strategy.model_validate(agent.MTF_EXAMPLE)
    assert s.market.timeframe == "5m"
    assert s.indicators[0].timeframe == "4h"
    assert s.sequence[0].timeframe == "15m"
    assert s.risk.stop_loss.type == "reference_level"
    assert s.risk.stop_loss.reference == "$sweep.low"
    assert s.risk.stop_loss.buffer_percent == 0.1
    assert s.bias.conditions[0].right == 1


def test_repair_exact_reported_failure_sequence(monkeypatch):
    good = copy.deepcopy(agent.MTF_EXAMPLE)
    bad = copy.deepcopy(good)
    bad["risk"]["stop_loss"]["type"] = "percent"
    replies = iter([agent._draft_example(bad), good, agent._draft_example(good)])
    prompts = []

    def ask(prompt):
        prompts.append(prompt)
        return next(replies)

    monkeypatch.setattr(agent, "ask_gemini", ask)
    result = agent.parse_strategy(USER_TEXT)
    assert len(prompts) == 3
    assert "unexpected stop reference" in prompts[1]
    assert "Rejected response:" in prompts[1]
    assert '"type": "percent"' in prompts[1].split("Rejected response:")[-1]
    assert "invalid AI response envelope" in prompts[2]
    assert "Never return a bare strategy" in prompts[2]
    assert result["status"] == "draft" and result["requires_user_approval"] is True
    assert result["strategy"]["risk"]["stop_loss"]["reference"] == "$sweep.low"
    assert result["strategy"]["risk"]["stop_loss"]["buffer_percent"] == 0.1
    assert result["strategy"]["sequence"][0]["timeframe"] == "15m"


def test_bare_strategy_never_silently_accepted(monkeypatch):
    monkeypatch.setattr(
        agent, "ask_gemini", lambda prompt: copy.deepcopy(agent.MTF_EXAMPLE)
    )
    with pytest.raises(agent.AIOutputError, match="No invalid strategy was executed"):
        agent.parse_strategy(USER_TEXT)


def test_stop_reference_never_silently_rewritten(monkeypatch):
    bad = copy.deepcopy(agent.MTF_EXAMPLE)
    bad["risk"]["stop_loss"]["type"] = "percent"
    monkeypatch.setattr(agent, "ask_gemini", lambda prompt: agent._draft_example(bad))
    with pytest.raises(agent.AIOutputError):
        agent.parse_strategy(USER_TEXT)


def test_unsupported_request_can_still_clarify(monkeypatch):
    monkeypatch.setattr(
        agent,
        "ask_gemini",
        lambda prompt: {
            "status": "clarification_required",
            "questions": ["Which execution timeframe?"],
            "assumptions": [],
            "strategy": None,
        },
    )
    result = agent.parse_strategy("unclear")
    assert result["strategy"] is None and result["requires_user_approval"] is True
