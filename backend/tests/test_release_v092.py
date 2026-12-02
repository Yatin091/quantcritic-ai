import copy, json
from pathlib import Path
from fastapi.testclient import TestClient
from app import research_v4 as v4, research_analyst as v9
from app.research_filters import describe
from app.research_cache import FeatureCache, active_cache
from app.market_audit import audit_market
from app.backtester import run
from app.market_data import fetch
from app.schemas import BacktestRequest
from app.main import app
import pytest

ROOT = Path(__file__).resolve().parents[1]


def request():
    d = json.loads((ROOT / "examples/macd_sma_demo.json").read_text())
    d["data"]["count"] = 900
    return BacktestRequest.model_validate(d)


def spec(ind, op, period=14, threshold=None):
    return v4.FilterSpec(
        indicator=ind,
        operator=op,
        period=period,
        threshold=threshold,
        rationale="untrusted model text",
    )


def test_mirror_and_description():
    s = request().strategy
    h = spec("EMA", "greater_than", 50)
    v = v4.build_variant(s, h, strict=True)
    assert (
        v.entries.long.conditions[-1].operator == "greater_than"
        and v.entries.short.conditions[-1].operator == "less_than"
    )
    assert (
        v.entries.long.conditions[0] == s.entries.long
        and v.entries.short.conditions[0] == s.entries.short
        and v.risk == s.risk
    )
    label, rationale, _ = describe(h, s)
    assert "Price > EMA(50)" in label and "Price < EMA(50)" in rationale
    for ind, t, m in [("RSI", 65, 35), ("RANGE_POSITION", 0.3, 0.7)]:
        v = v4.build_variant(s, spec(ind, "less_than", 14, t))
        assert (
            v.entries.long.conditions[-1].right == t
            and v.entries.short.conditions[-1].right == m
        )
    v = v4.build_variant(s, spec("ADX", "greater_than", 14, 25))
    assert v.entries.long.conditions[-1] == v.entries.short.conditions[-1]


def test_duplicate_and_contradiction():
    s = request().strategy
    for op in ("greater_than", "less_than"):
        with pytest.raises(ValueError, match="redundant or contradictory"):
            v4.build_variant(s, spec("SMA", op, 100), strict=True)


def test_cache_exact_results_and_scope():
    req = request()
    c = fetch(req.strategy.market, req.data)
    orig = run(req.strategy, c, req.settings)
    cache = FeatureCache()
    with cache.activate():
        assert run(req.strategy, c, req.settings) == orig
        assert run(req.strategy, c, req.settings) == orig
        assert cache.hits == 2
        assert run(req.strategy, c[:600], req.settings) == run(
            req.strategy, c[:600], req.settings
        )
    assert active_cache.get() is None and cache.bytes <= cache.limit


def test_market_audit_and_tampered_entry():
    req = request()
    c = fetch(req.strategy.market, req.data)
    r = run(req.strategy, c, req.settings)
    r["dataset"] = {"sha256": v4.fingerprint(c)}
    a = audit_market(req, r, c)
    assert r["trades"] and a["status"] == "PASS" and a["failed"] == 0
    bad = copy.deepcopy(r)
    bad["trades"][0]["entry"] += 1
    assert audit_market(req, bad, c)["status"] == "FAIL"
    bad = copy.deepcopy(r)
    bad["dataset"]["sha256"] = "wrong"
    assert audit_market(req, bad, c)["status"] == "FAIL"


def test_stream_completed_progress_and_result(monkeypatch, tmp_path):
    monkeypatch.setenv("QUANTCRITIC_RESEARCH_DB", str(tmp_path / "r.db"))
    body = {
        **request().model_dump(mode="json"),
        "use_ai": False,
        "options": {"experiments": 2, "folds": 2, "simulations": 100},
    }
    r = TestClient(app).post("/api/research/analyst/stream", json=body)
    assert r.status_code == 200
    events = [json.loads(x) for x in r.text.splitlines()]
    assert events[-1]["type"] == "result"
    out = events[-1]["result"]
    assert (
        len(
            [x for x in events if x.get("message", "").startswith("Completed backtest")]
        )
        == out["report"]["backtest_evaluations"]
    )
    assert (
        out["performance"]["feature_cache_hits"] > 0
        and out["hypothesis_screening"]["evaluated"] == 2
    )
    assert all(
        "unverified" in k
        for k in out["experiments"][1]["hypothesis"]
        if k.startswith("provider_")
    )


def test_stream_schedule_returns_result():
    d = json.loads((ROOT / "examples/scheduled_demo.json").read_text())
    d.update(use_ai=False, options={"experiments": 2, "folds": 2, "simulations": 100})
    r = TestClient(app).post("/api/research/analyst/stream", json=d)
    assert (
        r.status_code == 200 and json.loads(r.text.splitlines()[-1])["type"] == "result"
    )


def test_provider_prose_not_used_as_verified_explanation(monkeypatch, tmp_path):
    monkeypatch.setenv("QUANTCRITIC_RESEARCH_DB", str(tmp_path / "r.db"))
    # The provider may rank menu IDs, but cannot supply prose, metrics or arbitrary DSL.
    monkeypatch.setattr(
        v4.agent,
        "ask_gemini",
        lambda p: {"ids": ["0", "1"], "rationale": "untrusted model text"},
    )
    out = v9.research_v9(
        request(), True, v4.ResearchOptions(experiments=2, folds=2, simulations=100)
    )
    assert out["proposal_source"] == "targeted_controlled_fallback"
    assert all(
        "untrusted model text" not in e["hypothesis"]["rationale"]
        for e in out["experiments"][1:]
    )


def test_invalid_or_duplicate_hypotheses_screened_and_replenished(
    monkeypatch, tmp_path
):
    monkeypatch.setenv("QUANTCRITIC_RESEARCH_DB", str(tmp_path / "r.db"))
    monkeypatch.setattr(v4.agent, "ask_gemini", lambda p: {"ids": ["0", "0", "999"]})
    out = v9.research_v9(
        request(), True, v4.ResearchOptions(experiments=3, folds=2, simulations=100)
    )
    screen = out["hypothesis_screening"]
    assert screen["evaluated"] == 3
    assert (
        out["proposal_source"] == "targeted_controlled_fallback"
        and out["proposal_warning"]
    )
    assert (
        len(
            {
                json.dumps(
                    {k: v for k, v in e["strategy"].items() if k != "name"},
                    sort_keys=True,
                )
                for e in out["experiments"]
            }
        )
        == 4
    )
