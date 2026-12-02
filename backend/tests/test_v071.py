import json
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from app import intelligence as i, agent
from app.flexible import flexible_strategy
from app.main import app
from app.schemas import Candle
from app.trade_evidence import native_evidence


@pytest.fixture(autouse=True)
def memory(tmp_path, monkeypatch):
    monkeypatch.setenv("QUANTCRITIC_MEMORY_DB", str(tmp_path / "knowledge.db"))


EMA = "Backtest BTCUSDT Binance USDT-M Futures on the 15-minute timeframe. LONG only. RSI(14) crosses above 40. Candle closes above EMA(200). Account risk 1%. Take profit 1.5%. Stop loss 0.5%. No leverage. Enter at the next candle open."
SCHEDULE = "Trade BTCUSDT on 5m. Stop loss 2000 ticks. Take profit 6000 ticks. Daily UTC candle at 00:00. Bullish long, bearish short, doji skip. No leverage. Account risk 1%. One open position. Maximum one trade per UTC calendar day. Next candle open."
MTF = "Trade BTCUSDT long only. Require bullish break-based market structure on the 4H timeframe using swing length 3. Maintain bullish bias throughout the setup. Detect a sell-side liquidity sweep on 15m. Then wait for bullish CHoCH on 5m within 15 candles, bullish FVG on 5m within 10 candles and FVG retest with bullish directional close within 20 candles. Enter at next 5m candle open. Stop loss 0.1 percent below swept low. Target 3R. Risk 1 percent of equity. Invalidate setup if a 5m candle closes below swept low. No leverage."


@pytest.mark.parametrize(
    "text,tf,stop,target",
    [
        (EMA, "15m", 0.5, 3),
        (EMA.replace("0.5%", "0.75%").replace("1.5%", "2.25%"), "15m", 0.75, 3),
        (SCHEDULE, "5m", 2000, 6000),
        (
            SCHEDULE.replace("00:00", "12:00")
            .replace("2000", "3000")
            .replace("6000", "9000"),
            "5m",
            3000,
            9000,
        ),
        (MTF, "5m", 1, 3),
    ],
)
def test_flexible_realistic(text, tf, stop, target):
    assert i.local_strategy(text) is None
    s = flexible_strategy(text)
    assert (
        s
        and s["market"]["timeframe"] == tf
        and s["risk"]["stop_loss"]["value"] == stop
        and s["risk"]["take_profit"]["value"] == target
    )
    assert s["risk"]["account_risk_percent"] == 1
    if "ticks" in text:
        assert s["direction"] == "dynamic" and s["schedule"]["candle_open_time"] == (
            "12:00" if "12:00" in text else "00:00"
        )
    if text == MTF:
        assert s["indicators"][0]["timeframe"] == "4h" and [
            e["timeframe"] for e in s["sequence"]
        ] == ["15m", "5m", "5m", "5m"]


@pytest.mark.parametrize(
    "text",
    [
        EMA + " No indicators, market structure, or additional entry conditions.",
        SCHEDULE.replace("ticks", "points"),
        SCHEDULE.replace("Maximum one trade per UTC calendar day.", ""),
        MTF + " Skip Fridays.",
    ],
)
def test_unsupported_not_discarded(text):
    assert flexible_strategy(text) is None


def test_conflict_rejected():
    with pytest.raises(ValueError):
        flexible_strategy(EMA + " Stop loss 1%.")
    with pytest.raises(ValueError):
        flexible_strategy(EMA + " RR 1:4.")


def test_auto_approval_and_recall():
    c = TestClient(app)
    r = c.post("/api/strategy/parse", json={"text": EMA, "mode": "local"})
    assert r.status_code == 200, r.text
    d = r.json()["strategy"]
    assert c.get("/api/intelligence/stats").json()["active_examples"] == 0
    body = {"text": EMA, "strategy": d, "confirmed": True, "learn": True}
    a = c.post("/api/intelligence/approve", json=body)
    assert a.status_code == 200, a.text
    assert a.json()["learning"]["status"] == "learned"
    assert (
        c.post("/api/strategy/parse", json={"text": EMA, "mode": "local"}).json()[
            "intelligence"
        ]["source"]
        == "approved_memory"
    )
    body["text"] = EMA + " another"
    body["learn"] = False
    assert c.post("/api/intelligence/approve", json=body).status_code == 200
    assert c.get("/api/intelligence/stats").json()["active_examples"] == 1
    assert (
        c.post(
            "/api/intelligence/approve", json={**body, "confirmed": False}
        ).status_code
        == 422
    )


def test_related_examples_guide_real_provider_contract(monkeypatch):
    s = flexible_strategy(EMA)
    i.remember(EMA, s, True)
    prompt = EMA + " Only take the first setup each week."
    seen = []

    def mock(p):
        seen.append(p)
        return {
            "status": "clarification_required",
            "questions": ["Weekly entry cap is unsupported."],
            "assumptions": [],
            "strategy": None,
        }

    monkeypatch.setattr(agent, "ask_gemini", mock)
    r = i.parse_adaptive(prompt, agent.parse_strategy, "hybrid")
    assert r["strategy"] is None and r["intelligence"]["source"] == "gemini"
    assert (
        "Related user-approved examples" in seen[0]
        and "EMA 200 + RSI 14" in seen[0]
        and "current user text takes precedence" in seen[0]
    )
    assert i.stats()["active_examples"] == 1


def test_native_evidence_exact_and_split():
    rows = [
        Candle(
            timestamp=j * 300000,
            open=100 + j,
            high=102 + j,
            low=99 + j,
            close=101 + j,
            volume=1,
        )
        for j in range(500)
    ]
    trades = [
        dict(entry_timestamp=rows[20].timestamp, exit_timestamp=rows[25].timestamp),
        dict(entry_timestamp=rows[30].timestamp, exit_timestamp=rows[450].timestamp),
    ]
    e = native_evidence(rows, trades)
    assert len(e["windows"]) == 2 and e["windows"][1]["split"] and len(e["rows"]) < 120
    for trade, window in zip(trades, e["windows"]):
        subset = [r for a, b in window["parts"] for r in e["rows"][a:b]]
        assert trade["entry_timestamp"] in [r[0] for r in subset] and trade[
            "exit_timestamp"
        ] in [r[0] for r in subset]
        for r in subset:
            c = rows[r[0] // 300000]
            assert r == [c.timestamp, c.open, c.high, c.low, c.close, c.volume]
    assert len({r[0] for r in e["rows"]}) == len(e["rows"])


def test_actual_demo_trade_journal():
    req = json.loads(
        (Path(__file__).resolve().parents[1] / "examples/mtf_demo.json").read_text()
    )
    c = TestClient(app)
    res = c.post("/api/backtest/visual", json=req)
    assert res.status_code == 200, res.text
    d = res.json()
    assert (
        len(d["trades"]) == 19
        and len(d["trade_evidence"]["windows"]) == 19
        and len(d["chart"]["native_tail"]) == 2400
    )
    assert (
        d["chart"]["native_tail"][-1]["timestamp"]
        == d["dataset"]["end_ms_exclusive"] - 300000
    )
    assert all(
        t["entry_timestamp"]
        in [r[0] for a, b in w["parts"] for r in d["trade_evidence"]["rows"][a:b]]
        for t, w in zip(d["trades"], d["trade_evidence"]["windows"])
    )
    assert d["metrics"]["net_return_pct"] == pytest.approx(-3.6293433791230068)


def test_scheduled_demo_native_both_directions():
    req = json.loads(
        (
            Path(__file__).resolve().parents[1] / "examples/scheduled_demo.json"
        ).read_text()
    )
    d = TestClient(app).post("/api/backtest/visual", json=req).json()
    assert len(d["trades"]) == 52 and len(d["trade_evidence"]["windows"]) == 52
    assert {t["direction"] for t in d["trades"]} == {"long", "short"}
    assert d["metrics"]["net_return_pct"] == pytest.approx(23.213822164854037)
    for t, w in zip(d["trades"], d["trade_evidence"]["windows"]):
        stamps = {r[0] for a, b in w["parts"] for r in d["trade_evidence"]["rows"][a:b]}
        assert t["entry_timestamp"] in stamps and t["exit_timestamp"] in stamps
