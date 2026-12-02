import copy, json
from pathlib import Path
import pytest
from app.schemas import BacktestRequest, Strategy
from app.backtester import run
from app.execution_audit import audit_ledger
from app.analytics import summarize, critique
from app.research_v4 import ResearchOptions
from app.research_analyst import research_v9
from app import scheduled_research, agent
from test_position_sizing_v0992 import strategy, ST, mirror, request

ROOT = Path(__file__).resolve().parents[1]


def fixed(s, q):
    d = s.model_dump()
    d["risk"].update(
        account_risk_percent=None, account_risk_usdt=None, fixed_quantity=q
    )
    return Strategy.model_validate(d)


@pytest.mark.parametrize("scheduled", [True, False])
@pytest.mark.parametrize("side", [1, -1])
def test_fixed_quantity(scheduled, side):
    # Unscheduled fixture enters LONG only; mirror uses SHORT for scheduled tests.
    if not scheduled and side == -1:
        s = strategy(1, scheduled=False).model_dump()
        s.update(
            direction="short",
            entry={
                "mode": "all",
                "conditions": [
                    {"left": "close", "operator": "less_than", "right": "open"}
                ],
            },
        )
        s = Strategy.model_validate(s)
    else:
        s = strategy(1, scheduled=scheduled)
    cs = mirror(
        side,
        (87990, 88000, 87990, 88000),
        (88000, 88650, 87950, 88500),
        (88500, 88520, 88240, 88260),
    )
    for q in (0.01, 0.05):
        f = fixed(s, q)
        out = run(f, cs, ST)
        t = out["trades"][0]
        assert t["quantity"] == pytest.approx(q)
        assert t["position_sizing"]["sizing_mode"] == "fixed_quantity"
        assert t["position_sizing"]["requested_quantity"] == pytest.approx(q)
        assert t["planned_risk"] == pytest.approx(200 * q)
        assert audit_ledger(request(f, cs, ST), out)["status"] == "PASS"
        assert t["stop_history"][1]["stop"] == pytest.approx(t["entry"] + side * 250)
    f = fixed(s, 1)
    out = run(f, cs, ST)
    assert not out["trades"] and out["fixed_quantity_unaffordable_entries"] >= 1
    assert any(
        x["code"] == "FIXED_QUANTITY_UNAFFORDABLE"
        for x in critique(summarize(out, "5m"))
    )


@pytest.mark.parametrize("key", ["account_risk_percent", "account_risk_usdt"])
def test_exclusive_mode(key):
    d = fixed(strategy(1), 0.01).model_dump()
    d["risk"][key] = 1
    with pytest.raises(ValueError, match="exactly one"):
        Strategy.model_validate(d)


@pytest.mark.parametrize("mode", ["risk", "fixed"])
def test_scheduled_research_pipeline(mode, monkeypatch):
    monkeypatch.setenv("QUANTCRITIC_RESEARCH_MEMORY", "0")
    d = json.loads((ROOT / "examples/scheduled_risk_3pct_2y_api.json").read_text())
    d["data"] = {"source": "demo", "count": 15000}
    req = BacktestRequest.model_validate(d)
    if mode == "fixed":
        req.strategy = fixed(req.strategy, 0.01)
    baseline = req.strategy.model_dump_json()
    r = research_v9(
        req, False, ResearchOptions(experiments=6, folds=2, simulations=100)
    )
    assert req.strategy.model_dump_json() == baseline
    assert r["proposal_source"] == "scheduled_controlled"
    assert len(r["experiments"]) == 7 and r["hypothesis_screening"]["evaluated"] == 6
    assert r["analyst"]["selection_locked_before_holdout"]
    assert r["final_holdout"]["original"] is not None
    assert len(r["cost_stress"]["scenarios"]) == 4
    assert r["hypothesis_screening"]["follow_up"]["status"] in ("EVALUATED", "FALLBACK")
    for exp in r["experiments"]:
        s = Strategy.model_validate(exp["strategy"])
        assert s.schedule.allowed_weekdays == req.strategy.schedule.allowed_weekdays
        assert (
            s.direction == "dynamic"
            and s.risk.fixed_quantity == req.strategy.risk.fixed_quantity
            and s.risk.account_risk_percent == req.strategy.risk.account_risk_percent
        )
        assert (
            s.risk.exit_management == req.strategy.risk.exit_management
            and s.risk.max_notional_multiple == 1
        )
        assert not s.indicators
        if exp["id"] != "original":
            assert exp["hypothesis"]["indicator"] in ("SCHEDULE_RULE", "EXIT_RULE")
    assert "Controlled candidates preserve sizing" in r["report"]["html"]


def test_gemini_allowlist(monkeypatch):
    s = strategy(1)
    pool = scheduled_research.candidates(s)

    def fake(prompt, validate, *_):
        assert "Development:" in prompt and "No new rules" in prompt
        return validate({"ids": ["2", "0"]})

    monkeypatch.setattr(agent, "_validated_generation", fake)
    out, source, warning = scheduled_research.propose(s, {}, [], 2, True)
    assert [x[1]["kind"] for x in out] == [pool[2][1]["kind"], pool[0][1]["kind"]]
    assert source == "gemini_scheduled_controlled" and warning is None
    monkeypatch.setattr(
        agent, "_validated_generation", lambda p, v, *a: v({"ids": ["0", "0"]})
    )
    out, source, warning = scheduled_research.propose(s, {}, [], 2, True)
    assert source == "scheduled_controlled_fallback" and warning and len(out) == 2
