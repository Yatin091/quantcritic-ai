import copy, json, sqlite3
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from app import research_v4 as v4
from app import research_analyst as v9
from app.schemas import BacktestRequest, Strategy
from app.semantic_equivalence import fingerprint, signal_probe
from app.main import app

ROOT = Path(__file__).resolve().parents[1]


def fixture(name="bollinger_demo"):
    return json.loads((ROOT / "examples" / f"{name}.json").read_text())


def req(count=600):
    d = fixture()
    d["data"]["count"] = count
    return BacktestRequest.model_validate(d)


OPTIONS = v4.ResearchOptions(experiments=2, folds=2, simulations=100)


@pytest.fixture
def report(monkeypatch, tmp_path):
    monkeypatch.setenv("QUANTCRITIC_RESEARCH_DB", str(tmp_path / "research.db"))
    return v9.research_v9(req(), False, OPTIONS)


def test_original_and_selected_holdout_only_after_lock(monkeypatch, tmp_path):
    monkeypatch.setenv("QUANTCRITIC_RESEARCH_DB", str(tmp_path / "research.db"))
    orig = v4.run
    fetch = v4.fetch
    calls = []
    fetches = []

    def r(s, c, settings, trade_start=0):
        calls.append((s.name, len(c), trade_start))
        return orig(s, c, settings, trade_start=trade_start)

    def f(*a):
        fetches.append(1)
        return fetch(*a)

    monkeypatch.setattr(v4, "run", r)
    monkeypatch.setattr(v4, "fetch", f)
    out = v9.research_v9(req(), False, OPTIONS)
    hold = [x for x in calls if x[1] == 600]
    assert fetches == [1] and hold == calls[-len(hold) :]
    assert set(hold) == {
        (out["selection"]["selected"], 600, 480),
        (req().strategy.name, 600, 480),
    }
    assert len(hold) == len(set(hold))
    assert out["analyst"]["selection_locked_before_holdout"]
    assert out["report"]["backtest_evaluations"] == len(calls)
    assert all(x[1] <= 480 for x in calls[: -len(hold)])


def test_metric_deltas_and_negative_edge(report):
    a = report["analyst"]
    m = a["comparisons"]["holdout"]["net_return_pct"]
    assert m["delta"] == pytest.approx(m["selected"] - m["original"])
    assert report["selection"]["verdict"] == a["verdict"]
    if (
        a["comparisons"]["validation"]["net_return_pct"]["selected"] <= 0
        and a["verdict"] != "INSUFFICIENT_DATA"
    ):
        assert a["verdict"] == "NO_VALIDATED_EDGE"
    json.dumps(report, allow_nan=False)


def test_cost_addback_not_simulated_zero_fee():
    m = {
        "total_trades": 40,
        "net_profit": -200,
        "total_fees": 100,
        "max_drawdown_pct": 20,
        "expectancy": -5,
    }
    f = next(
        x for x in v9.findings(m, "Development") if x["code"] == "COST_ATTRIBUTION"
    )
    assert (
        "fees alone do not explain" in f["detail"]
        and "not a zero-fee backtest" in f["action"]
    )
    m["total_fees"] = 300
    assert (
        "becomes positive"
        in next(
            x for x in v9.findings(m, "Development") if x["code"] == "COST_ATTRIBUTION"
        )["detail"]
    )


def test_report_html_escaped_and_contains_audit_evidence(report):
    report["experiments"][0]["strategy"]["name"] = "<script>alert(1)</script>"
    h = v9.render_html(report)
    assert (
        "<script>" not in h and "&lt;script&gt;" in h and "Content-Security-Policy" in h
    )
    for text in (
        "Original versus selected",
        "Experiment evidence",
        "Holdout trade examples",
        "Limitations",
        "Original DSL",
        "Selected DSL",
        "Walk-forward",
    ):
        assert text in h
    assert report["dataset"]["sha256"] in h


def test_experience_automatic_dedup_and_no_raw_data(report):
    assert report["experience"]["status"] == "recorded"
    assert v9.record_experience(report)["status"] == "already_recorded"
    with sqlite3.connect(v9.memory_path()) as db:
        rows = db.execute("SELECT summary FROM experience").fetchall()
    assert len(rows) == 1
    data = json.loads(rows[0][0])
    assert "strategy" not in data and "candles" not in data and "trades" not in data
    assert "experiments" in data and "dataset_sha256" in data


def test_experience_same_strategy_history_and_disabled(report, monkeypatch):
    second = copy.deepcopy(report)
    second["dataset"]["sha256"] = "different"
    x = v9.record_experience(second)
    assert (
        x["status"] == "recorded"
        and len(x["recent"]) == 1
        and x["recent"][0]["dataset_sha256"] == report["dataset"]["sha256"]
    )
    monkeypatch.setenv("QUANTCRITIC_RESEARCH_MEMORY", "0")
    assert v9.record_experience(second)["status"] == "disabled"


def test_provider_failure_fallback_is_explicit(monkeypatch, tmp_path):
    monkeypatch.setenv("QUANTCRITIC_RESEARCH_DB", str(tmp_path / "research.db"))

    def fail(*a):
        raise RuntimeError("provider unavailable")

    monkeypatch.setattr(v4.agent, "ask_gemini", fail)
    r = v9.research_v9(req(), True, OPTIONS)
    assert (
        r["proposal_source"] == "targeted_controlled_fallback"
        and r["proposal_warning"]
        and r["mode"] != "gemini_multi_hypothesis"
    )


def test_ai_receives_development_only(monkeypatch, tmp_path):
    monkeypatch.setenv("QUANTCRITIC_RESEARCH_DB", str(tmp_path / "research.db"))
    prompts = []

    def ask(p):
        prompts.append(p)
        return {"ids": ["0", "1"]}

    monkeypatch.setattr(v4.agent, "ask_gemini", ask)
    r = v9.research_v9(req(), True, OPTIONS)
    assert r["proposal_source"] == "gemini_targeted" and len(prompts) == 1
    assert (
        "Development: " in prompts[0]
        and "final_holdout" not in prompts[0]
        and "research experience" not in prompts[0]
    )


def test_research_api_and_legacy_api(monkeypatch, tmp_path):
    monkeypatch.setenv("QUANTCRITIC_RESEARCH_DB", str(tmp_path / "research.db"))
    with TestClient(app) as c:
        assert c.get("/health").json()["version"] == "1.0.3"
        r = c.post(
            "/api/research/analyst",
            json={
                **req(300).model_dump(mode="json"),
                "use_ai": False,
                "options": OPTIONS.model_dump(),
            },
        )
        assert r.status_code == 200, r.text
        assert r.json()["version"] == "0.9.0"
        r = c.post(
            "/api/research/advanced",
            json={**req(300).model_dump(mode="json"), "options": OPTIONS.model_dump()},
        )
        assert r.status_code == 200 and r.json()["version"] == "0.4.0"


def test_equivalent_operand_swaps_and_group_order():
    a = fixture()["strategy"]
    b = copy.deepcopy(a)
    c = b["entries"]["long"]["conditions"]
    c.reverse()
    for x in c:
        x["left"], x["right"] = x["right"], x["left"]
        x["operator"] = {"greater_than": "less_than", "less_than": "greater_than"}[
            x["operator"]
        ]
    assert fingerprint(a) == fingerprint(b)


def test_cross_expansion_and_vwap_unused_period():
    a = fixture("vwap_demo")["strategy"]
    b = copy.deepcopy(a)
    b["indicators"][0]["period"] = 50
    b["entries"]["long"]["conditions"] = [
        {"left": "close[1]", "operator": "less_or_equal", "right": "v[1]"},
        {"left": "close", "operator": "greater_than", "right": "v"},
    ]
    assert fingerprint(a) == fingerprint(b)
    b["entries"]["long"]["conditions"][0]["operator"] = "less_than"
    assert fingerprint(a) != fingerprint(b)


def test_supertrend_flip_discrete_direction():
    a = fixture("supertrend_demo")["strategy"]
    b = copy.deepcopy(a)
    b["entries"]["long"]["conditions"] = [
        {"left": "st.direction[1]", "operator": "equal_to", "right": -1},
        {"left": "st.direction", "operator": "equal_to", "right": 1},
    ]
    assert fingerprint(a) == fingerprint(b)


def test_stoch_rsi_alias_and_risk_equivalence():
    a = fixture("stoch_rsi_demo")["strategy"]
    b = copy.deepcopy(a)
    b["entries"]["long"]["conditions"][0]["left"] = "sr"
    b["risk"]["take_profit"] = {"type": "percent", "value": 2}
    assert fingerprint(a) == fingerprint(b)
    b["risk"]["take_profit"]["value"] = 2.1
    assert fingerprint(a) != fingerprint(b)


def test_real_signal_difference_and_sample_match_not_proof():
    a = fixture()["strategy"]
    b = copy.deepcopy(a)
    b["entries"]["long"]["conditions"][0]["operator"] = "greater_than"
    assert fingerprint(a) != fingerprint(b)
    p = signal_probe(a, b, 500)
    assert (
        p["status"] == "sample_mismatch"
        and p["missing_signals"] + p["extra_signals"] > 0
    )
    b = copy.deepcopy(a)
    b["risk"]["stop_loss"]["value"] = 0.9
    assert fingerprint(a) != fingerprint(b)
    assert signal_probe(a, b, 500)["status"] == "sample_match"


def test_robustness_does_not_override_negative_holdout(report):
    r = copy.deepcopy(report)
    r["final_holdout"]["selected_only"]["total_trades"] = 50
    r["final_holdout"]["selected_only"]["net_return_pct"] = -1
    s = next(x for x in r["experiments"] if x["selected"])
    s["validation"]["total_trades"] = 50
    s["validation"]["net_return_pct"] = 1
    r["robustness"]["checks"] = {k: True for k in r["robustness"]["checks"]}
    assert v9.analyze(r)["verdict"] == "NO_VALIDATED_EDGE"


def test_holdout_relative_improvement_not_confirmed(report):
    r = copy.deepcopy(report)
    r["selection"]["selected_id"] = "variant_1"
    s = next(x for x in r["experiments"] if x["id"] == "variant_1")
    s["validation"].update(total_trades=50, net_return_pct=5)
    r["final_holdout"]["selected_only"].update(
        total_trades=50, net_return_pct=2, max_drawdown_pct=5
    )
    r["final_holdout"]["original"].update(net_return_pct=3, max_drawdown_pct=5)
    assert v9.analyze(r)["verdict"] == "IMPROVEMENT_NOT_CONFIRMED"
