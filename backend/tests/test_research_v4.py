import json
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from app import research_v4 as v4
from app.schemas import BacktestRequest, Strategy
from app.main import app


def request(name="ema", count=None):
    d = json.loads(
        (Path(__file__).resolve().parents[1] / "examples" / f"{name}.json").read_text()
    )
    if count:
        d["data"]["count"] = count
    return BacktestRequest.model_validate(d)


def test_filter_preserves_every_original_rule_and_bias():
    original = request("mtf_demo").strategy
    s = v4.build_variant(original, v4.offline_specs(original, 3)[0])
    for k in (
        "market",
        "risk",
        "bias",
        "sequence",
        "direction",
        "swing_length",
        "invalidation",
        "execution",
        "version",
    ):
        assert getattr(s, k) == getattr(original, k)
    assert s.indicators[:-1] == original.indicators
    assert s.entry.conditions[-1].left == "close"
    assert s.entry.conditions[-1].right == s.indicators[-1].id
    assert original.entry is None


def test_filter_and_preserves_existing_entry():
    original = request().strategy
    s = v4.build_variant(original, v4.offline_specs(original, 3)[1])
    assert s.entry.conditions[0] == original.entry
    assert s.entry.mode == "all"


def test_reject_invalid_filter_and_timeframe():
    with pytest.raises(ValueError):
        v4.FilterSpec(
            rationale="bad", indicator="RSI", operator="greater_than", threshold=150
        )
    with pytest.raises(ValueError):
        v4.FilterSpec(
            rationale="bad", indicator="EMA", operator="greater_than", threshold=50
        )
    with pytest.raises(ValueError):
        v4.build_variant(
            request().strategy,
            v4.FilterSpec(
                rationale="bad",
                indicator="ADX",
                operator="greater_than",
                threshold=25,
                timeframe="5m",
            ),
        )


def test_ai_batch_repairs_duplicate_hypotheses(monkeypatch):
    original = request().strategy
    specs = [x.model_dump(mode="json") for x in v4.offline_specs(original, 2)]
    prompts = []

    def ask(p):
        prompts.append(p)
        return (
            {"hypotheses": [specs[0], specs[0]]}
            if len(prompts) == 1
            else {"hypotheses": specs}
        )

    monkeypatch.setattr(v4.agent, "ask_gemini", ask)
    result = v4.propose(original, {"total_trades": 12}, [], 2)
    assert (
        len(result) == 2 and len(prompts) == 2 and "duplicate hypothesis" in prompts[1]
    )


def test_mc_is_deterministic_and_uses_compounding():
    a = v4.monte_carlo([0.01] * 10, 100, 42)
    assert a == v4.monte_carlo([0.01] * 10, 100, 42)
    assert a["return_median_pct"] == pytest.approx(((1.01**10) - 1) * 100)
    assert a["drawdown_p95_pct"] == 0
    assert v4.monte_carlo([0.01] * 9)["status"] == "INSUFFICIENT_DATA"
    assert v4.monte_carlo([-0.01] * 10, 100)["negative_return_frequency_pct"] == 100


def test_relative_ranking_does_not_confuse_positive_edge():
    metrics = {
        "original": {"total_trades": 20, "net_return_pct": -10, "max_drawdown_pct": 20},
        "variant_1": {"total_trades": 15, "net_return_pct": -5, "max_drawdown_pct": 10},
        "variant_2": {"total_trades": 4, "net_return_pct": 10, "max_drawdown_pct": 1},
    }
    assert v4.rank_choice(metrics, 10) == "variant_1"


def test_real_engine_one_fetch_and_holdout_only_once(monkeypatch):
    req = request(count=600)
    actual_fetch = v4.fetch
    actual_run = v4.run
    calls = []
    fetched = []

    def fetch(*a):
        fetched.append(1)
        return actual_fetch(*a)

    def run(strategy, candles, settings, trade_start=0):
        calls.append((strategy.name, len(candles), trade_start))
        return actual_run(strategy, candles, settings, trade_start=trade_start)

    monkeypatch.setattr(v4, "fetch", fetch)
    monkeypatch.setattr(v4, "run", run)
    out = v4.research_v4(
        req, options=v4.ResearchOptions(experiments=2, folds=2, simulations=100)
    )
    assert fetched == [1]
    assert len([c for c in calls if c[1] == 600]) == 1
    assert calls[-1] == (out["selection"]["selected"], 600, 480)
    assert all(c[1] <= 480 for c in calls[:-1])
    assert out["dataset"]["candles"] == 600
    assert len(out["experiments"]) == 3
    assert len(out["cost_stress"]["scenarios"]) == 4
    assert out["cost_stress"]["scenarios"][3]["fee_bps"] == req.settings.fee_bps * 2
    for f in out["walk_forward"]["folds"]:
        assert f["train"][1] == f["test"][0] and f["test"][1] <= 480
    json.dumps(out, allow_nan=False)


def test_advanced_api_and_legacy_health():
    client = TestClient(app)
    r = client.post(
        "/api/research/advanced",
        json={
            **request(count=300).model_dump(mode="json"),
            "options": {"experiments": 2, "folds": 2, "simulations": 100},
        },
    )
    assert r.status_code == 200, r.text
    assert r.json()["version"] == "0.4.0"
    assert client.get("/health").status_code == 200


def test_sensitivity_bounds():
    s = v4.FilterSpec(
        rationale="x", indicator="EMA", period=500, operator="greater_than"
    )
    assert [x.period for x in v4.sensitivity_specs(s)] == [400]
    s = v4.FilterSpec(
        rationale="x", indicator="RANGE_POSITION", operator="less_than", threshold=0.05
    )
    assert [x.threshold for x in v4.sensitivity_specs(s)] == pytest.approx([0.15])


def test_mocked_ai_research_receives_no_validation_or_holdout(monkeypatch):
    req = request(count=600)
    messages = []
    specs = v4.offline_specs(req.strategy, 2)

    def ask(prompt):
        messages.append(prompt)
        return {"hypotheses": [s.model_dump(mode="json") for s in specs]}

    monkeypatch.setattr(v4.agent, "ask_gemini", ask)
    out = v4.research_v4(
        req, True, v4.ResearchOptions(experiments=2, folds=2, simulations=100)
    )
    assert len(messages) == 1
    assert "Development: " in messages[0] and "final_holdout" not in messages[0]
    assert out["mode"] == "gemini_multi_hypothesis"
    assert out["experiments"][1]["hypothesis"]["indicator"] == "EMA"
    assert out["report"]["source"] == "deterministic_metrics"
