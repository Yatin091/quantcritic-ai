import json
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from app import intelligence as i, agent
from app.main import app
from app.schemas import Candle
from app.trade_evidence import native_evidence
from app.strategy_titles import professional_title


@pytest.fixture(autouse=True)
def memory(tmp_path, monkeypatch):
    monkeypatch.setenv("QUANTCRITIC_MEMORY_DB", str(tmp_path / "knowledge.db"))


HINGLISH = "BTCUSDT ko 15m par backtest karo. Sirf long trade lo. Candle EMA(200) ke upar close ho. RSI(14) 40 ko upar cross kare. SL 0.5% rakho. TP 3R rakho. Account ka 1% risk rakho. Leverage nahi. Agli candle open par entry lo."
SCHEDULE = "BTCUSDT ko 5m par backtest karo. Roz 00:00 UTC ki candle. Hari candle par long, laal candle par short, doji skip. SL 2000 ticks rakho. TP 6000 ticks rakho. Account ka 1% risk rakho. Leverage nahi. Ek din me ek hi trade UTC. Ek hi position open rakho. Agli candle open par entry lo."


def test_default_auto_route_hinglish(monkeypatch):
    def forbidden(*args):
        raise AssertionError("No provider needed")

    monkeypatch.setattr(agent, "ask_gemini", forbidden)
    c = TestClient(app)
    d = c.post("/api/strategy/parse", json={"text": HINGLISH}).json()
    assert d["intelligence"]["source"] == "local_rules", d
    s = d["strategy"]
    assert s["name"] == "BTCUSDT · 15m · EMA 200 + RSI 14 · LONG"
    assert (
        s["risk"]["stop_loss"]["value"] == 0.5
        and s["risk"]["take_profit"]["value"] == 3
        and s["risk"]["account_risk_percent"] == 1
    )
    assert s["entry"]["conditions"][1]["operator"] == "crosses_above"
    a = c.post(
        "/api/intelligence/approve",
        json={"text": HINGLISH, "strategy": s, "learn": True, "confirmed": True},
    )
    assert a.status_code == 200, a.text
    assert (
        c.post("/api/strategy/parse", json={"text": HINGLISH}).json()["intelligence"][
            "source"
        ]
        == "approved_memory"
    )
    new = c.post(
        "/api/strategy/parse", json={"text": HINGLISH.replace("0.5%", "0.75%")}
    ).json()
    assert (
        new["intelligence"]["source"] == "local_rules"
        and new["strategy"]["risk"]["stop_loss"]["value"] == 0.75
    )


def test_scheduled_hinglish():
    d = TestClient(app).post("/api/strategy/parse", json={"text": SCHEDULE}).json()
    assert d["intelligence"]["source"] == "local_rules", d
    s = d["strategy"]
    assert (
        s["schedule"]["candle_open_time"] == "00:00"
        and s["direction"] == "dynamic"
        and s["risk"]["stop_loss"]["value"] == 2000
        and s["risk"]["take_profit"]["value"] == 6000
    )
    assert "00:00 UTC Candle Direction" in s["name"]


def test_unfamiliar_language_keeps_all_rules(monkeypatch):
    seen = []

    def provider(prompt):
        seen.append(prompt)
        return {
            "status": "clarification_required",
            "questions": ["Monday restriction not supported."],
            "strategy": None,
            "assumptions": [],
        }

    monkeypatch.setattr(agent, "ask_gemini", provider)
    text = HINGLISH + " Monday ko trade mat lena."
    d = TestClient(app).post("/api/strategy/parse", json={"text": text}).json()
    assert d["intelligence"]["source"] == "gemini" and d["strategy"] is None
    assert text in seen[0] and "Hindi, Hinglish" in seen[0]
    assert i.stats()["active_examples"] == 0


def test_missing_explicit_utc_not_assumed():
    assert (
        i.parse_adaptive(
            SCHEDULE.replace("trade UTC", "trade"),
            lambda x: i._clarify("Which timezone?"),
        )["strategy"]
        is None
    )


def test_names_old_memory_and_custom_name():
    s = i.local_strategy(i.LOCAL_EMA)
    s["name"] = "Local pullback strategy"
    i.remember("legacy approved prompt", s, True)
    d = i.parse_adaptive("legacy approved prompt", lambda _: None)
    assert (
        d["strategy"]["name"].startswith("BTCUSDT")
        and d["strategy"]["risk"] == s["risk"]
    )
    s["name"] = "Local Office Trading Research"
    assert professional_title(s)["name"] == s["name"]


def test_continuous_long_trade_and_deduplication():
    step = 300000
    rows = [
        Candle(
            timestamp=j * step,
            open=100 + j,
            high=102 + j,
            low=99 + j,
            close=101 + j,
            volume=1,
        )
        for j in range(1000)
    ]
    trades = [
        dict(entry_timestamp=rows[50].timestamp, exit_timestamp=rows[700].timestamp),
        dict(entry_timestamp=rows[710].timestamp, exit_timestamp=rows[900].timestamp),
    ]
    e = native_evidence(rows, trades, timeframe="5m")
    assert e["continuous"] and len(e["rows"]) <= len(rows)
    assert len({row[0] for row in e["rows"]}) == len(e["rows"])
    for t, w in zip(trades, e["windows"]):
        assert not w["split"] and len(w["parts"]) == 1
        a, b = w["parts"][0]
        subset = e["rows"][a:b]
        stamps = [r[0] for r in subset]
        assert t["entry_timestamp"] in stamps and t["exit_timestamp"] in stamps
        assert all(y - x == step for x, y in zip(stamps, stamps[1:]))
        assert subset[0][0] % 14400000 == 0
        for row in subset:
            c = rows[row[0] // step]
            assert row == [c.timestamp, c.open, c.high, c.low, c.close, c.volume]


@pytest.mark.parametrize(
    "example,count,ret",
    [
        ("mtf_demo.json", 19, -3.6293433791230068),
        ("scheduled_demo.json", 52, 23.213822164854037),
    ],
)
def test_full_demo_chart_coverage(example, count, ret):
    req = json.loads(
        (Path(__file__).resolve().parents[1] / "examples" / example).read_text()
    )
    response = TestClient(app).post("/api/backtest/visual", json=req)
    assert response.status_code == 200, response.text
    d = response.json()
    e = d["trade_evidence"]
    assert (
        e["continuous"]
        and len(d["trades"]) == count
        and d["metrics"]["net_return_pct"] == pytest.approx(ret)
    )
    for trade, w in zip(d["trades"], e["windows"]):
        assert not w["split"]
        a, b = w["parts"][0]
        stamps = [r[0] for r in e["rows"][a:b]]
        assert (
            all(y - x == 300000 for x, y in zip(stamps, stamps[1:]))
            and trade["entry_timestamp"] in stamps
            and trade["exit_timestamp"] in stamps
        )
