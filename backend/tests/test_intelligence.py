import copy
import pytest
from fastapi.testclient import TestClient
from app import intelligence as i
from app.schemas import Strategy
from app.main import app


@pytest.fixture(autouse=True)
def memory(tmp_path, monkeypatch):
    monkeypatch.setenv("QUANTCRITIC_MEMORY_DB", str(tmp_path / "memory.db"))


def no_provider(text):
    raise AssertionError("Provider must not be called")


def test_local_ema_and_risk_distinction():
    r = i.parse_adaptive(i.LOCAL_EMA, no_provider, "local")
    s = r["strategy"]
    assert r["intelligence"]["source"] == "local_rules" and r["requires_user_approval"]
    assert (
        s["risk"]["account_risk_percent"] == 1
        and s["risk"]["stop_loss"]["value"] == 0.5
        and s["risk"]["take_profit"]["value"] == 3
    )
    assert s["entry"]["conditions"][1]["operator"] == "crosses_above"
    assert s["market"]["timeframe"] == "15m"


def test_local_schedule_midnight_ticks():
    s = i.local_strategy(i.LOCAL_SCHEDULE)
    assert s["schedule"]["candle_open_time"] == "00:00" and s["direction"] == "dynamic"
    assert (
        s["risk"]["point_size_source"] == "exchange_tick_size"
        and s["risk"]["stop_loss"]["value"] == 2000
        and s["risk"]["take_profit"]["value"] == 6000
    )


def test_local_parameter_variation():
    text = (
        i.LOCAL_CROSSOVER.replace("BTCUSDT", "ETHUSDT")
        .replace("EMA(20)", "EMA(9)")
        .replace("EMA(50)", "EMA(21)")
        .replace("LONG", "SHORT")
        .replace("above", "below")
    )
    s = i.local_strategy(text)
    assert (
        s["market"]["symbol"] == "ETHUSDT"
        and s["direction"] == "short"
        and s["indicators"][0]["period"] == 9
        and s["entry"]["conditions"][0]["operator"] == "crosses_below"
    )


def test_unsupported_extra_instruction_not_ignored():
    r = i.parse_adaptive(i.LOCAL_EMA + " Never trade on Mondays.", no_provider, "local")
    assert r["status"] == "clarification_required" and r["strategy"] is None


def test_invalid_schedule_clarifies():
    r = i.parse_adaptive(
        i.LOCAL_SCHEDULE.replace("00:00", "00:03"), no_provider, "local"
    )
    assert r["status"] == "clarification_required"


def test_explicit_approval_and_exact_reuse():
    prompt = "A user-approved custom trading description."
    s = i.local_strategy(i.LOCAL_EMA)
    with pytest.raises(ValueError):
        i.remember(prompt, s, False)
    assert i.stats()["active_examples"] == 0
    v = i.remember(prompt, s, True)
    r = i.parse_adaptive(prompt, no_provider, "hybrid")
    assert r["strategy"] == s and r["intelligence"]["memory_id"] == v["id"]
    assert (
        i.parse_adaptive(prompt + " Risk 2%.", no_provider, "local")["strategy"] is None
    )
    assert i.stats()["counters"]["memory_hits"] == 1


def test_correction_version_rollback_delete():
    prompt = "Corrected risk rules"
    s = i.local_strategy(i.LOCAL_EMA)
    a = i.remember(prompt, s, True)
    assert i.remember(prompt, s, True)["status"] == "already_learned"
    new = copy.deepcopy(s)
    new["risk"]["stop_loss"]["value"] = 0.8
    b = i.remember(prompt, new, True)
    assert b["supersedes"] == a["id"]
    assert (
        i.parse_adaptive(prompt, no_provider)["strategy"]["risk"]["stop_loss"]["value"]
        == 0.8
    )
    i.activate(a["id"], True)
    assert (
        i.parse_adaptive(prompt, no_provider)["strategy"]["risk"]["stop_loss"]["value"]
        == 0.5
    )
    i.forget(a["id"], True)
    assert i.parse_adaptive(prompt, no_provider, "local")["strategy"] is None
    assert i.stats()["saved_versions"] == 1


def test_no_automatic_learning_from_provider():
    s = i.local_strategy(i.LOCAL_EMA)
    r = i.parse_adaptive("Unknown strategy", lambda text: i._draft(s, "gemini", []))
    assert r["intelligence"]["source"] == "gemini" and i.stats()["active_examples"] == 0


def test_provider_error_count():
    def unavailable(text):
        raise RuntimeError("503")

    with pytest.raises(RuntimeError):
        i.parse_adaptive("Unknown strategy", unavailable)
    assert i.stats()["counters"]["provider_errors"] == 1


def test_forced_gemini_bypasses_local():
    r = i.parse_adaptive(
        i.LOCAL_EMA,
        lambda text: i._draft(i.local_strategy(i.LOCAL_EMA), "gemini", []),
        "gemini",
    )
    assert (
        r["intelligence"]["source"] == "gemini"
        and i.stats()["counters"]["provider_requests"] == 1
    )


def test_invalid_memory_not_promoted():
    s = i.local_strategy(i.LOCAL_EMA)
    s["risk"]["account_risk_percent"] = 99
    with pytest.raises(ValueError):
        i.remember("Invalid risk", s, True)
    assert i.stats()["active_examples"] == 0


def test_api_roundtrip():
    c = TestClient(app)
    r = c.post("/api/strategy/parse", json={"text": i.LOCAL_EMA, "mode": "local"})
    assert r.status_code == 200, r.text
    strategy = r.json()["strategy"]
    body = {"text": "Approved custom wording", "strategy": strategy, "confirmed": True}
    assert (
        c.post("/api/intelligence/learn", json={**body, "confirmed": False}).status_code
        == 422
    )
    saved = c.post("/api/intelligence/learn", json=body)
    assert saved.status_code == 200, saved.text
    again = c.post("/api/strategy/parse", json={"text": body["text"], "mode": "local"})
    assert again.json()["intelligence"]["source"] == "approved_memory"
    assert c.get("/api/intelligence/stats").json()["active_examples"] == 1
    assert len(c.get("/api/intelligence/templates").json()["templates"]) == 3
    assert (
        c.post(
            "/api/intelligence/examples/" + str(saved.json()["id"]) + "/delete",
            json={"confirmed": True},
        ).status_code
        == 200
    )
