import copy
import pytest
from fastapi.testclient import TestClient
from app import agent, scheduled
from app.schemas import Strategy, BacktestRequest, Candle, Settings
from app.backtester import run
from app.main import app

STEP = 300000
DAY = 86400000
NOON = 43200000


def spec(**kwargs):
    d = copy.deepcopy(agent.SCHEDULE_EXAMPLE)
    d["risk"].update(point_size_source="manual", point_size=0.1)
    d.update(kwargs)
    return d


def candles(days=3):
    rows = []
    for i in range(days * 288):
        t = i * STEP
        o = 1000
        close = 1000
        if t % DAY == NOON:
            close = 1001 if t // DAY == 0 else 999 if t // DAY == 1 else 1000
        # Signal candle wick is intentionally huge: cannot exit before entry.
        high, low = (1100, 900) if t % DAY in (NOON, NOON + STEP) else (1002, 998)
        rows.append(
            Candle(timestamp=t, open=o, high=high, low=low, close=close, volume=1)
        )
    return rows


def test_long_short_doji_next_open_and_ambiguous():
    r = run(
        Strategy.model_validate(spec()), candles(), Settings(fee_bps=0, slippage_bps=0)
    )
    assert len(r["trades"]) == 2 and r["ambiguous_bars"] == 2
    for i, t in enumerate(r["trades"]):
        assert t["direction"] == ("long" if i == 0 else "short")
        assert t["signal_timestamp"] == i * DAY + NOON
        assert t["entry_timestamp"] == i * DAY + NOON + STEP
        assert t["exit_timestamp"] == t["entry_timestamp"]
        assert t["exit_reason"] == "stop_ambiguous"
        assert abs(t["entry"] - t["stop"]) == 20 and abs(t["target"] - t["entry"]) == 60
        assert t["entry"] * t["quantity"] <= 10000
    assert r["schedule_stats"]["doji"] == 1


def test_position_held_across_midnight_blocks_next_signal():
    rows = candles(2)
    for i, c in enumerate(rows):
        if c.timestamp >= NOON + STEP:
            rows[i] = c.model_copy(update={"high": 1002, "low": 998})
    r = run(Strategy.model_validate(spec()), rows, Settings(fee_bps=0, slippage_bps=0))
    assert len(r["trades"]) == 1 and r["schedule_stats"]["position_open"] == 1
    assert r["trades"][0]["exit_reason"] == "end_of_data"


def test_last_signal_no_next_bar():
    r = run(Strategy.model_validate(spec()), candles()[:145], Settings())
    assert not r["trades"] and r["schedule_stats"]["no_next_candle"] == 1


@pytest.mark.parametrize(
    "change",
    [
        {"direction": "long"},
        {"schedule": None},
        {"market": {"symbol": "BTCUSDT", "timeframe": "1d"}},
        {"schedule": {"candle_open_time": "12:02"}},
        {"schedule": {"candle_open_time": "12:00", "timezone": "Asia/Kolkata"}},
        {"schedule": {"candle_open_time": "12:00", "max_trades_per_day": 2}},
    ],
)
def test_reject_incompatible_rules(change):
    with pytest.raises(ValueError):
        Strategy.model_validate(spec(**change))


def test_point_source_required():
    d = spec()
    d["risk"].pop("point_size")
    with pytest.raises(ValueError):
        Strategy.model_validate(d)


def test_binance_metadata_once_and_quantity_grid(monkeypatch):
    calls = []

    class Response:
        def raise_for_status(self):
            pass

        def json(self):
            return {
                "symbols": [
                    {
                        "symbol": "BTCUSDT",
                        "filters": [
                            {"filterType": "PRICE_FILTER", "tickSize": "0.10"},
                            {
                                "filterType": "LOT_SIZE",
                                "stepSize": "0.001",
                                "minQty": "0.001",
                                "maxQty": "100",
                            },
                            {
                                "filterType": "MARKET_LOT_SIZE",
                                "stepSize": "0.002",
                                "minQty": "0.002",
                                "maxQty": "50",
                            },
                            {"filterType": "MIN_NOTIONAL", "notional": "5"},
                        ],
                    }
                ]
            }

    def get(url, **kw):
        calls.append(url)
        return Response()

    monkeypatch.setattr(scheduled.httpx, "get", get)
    r = run(Strategy.model_validate(agent.SCHEDULE_EXAMPLE), candles(), Settings())
    assert len(calls) == 1 and calls[0].endswith("/exchangeInfo")
    assert r["instrument"]["point_size"] == "0.10"
    for t in r["trades"]:
        assert abs(t["entry"] - t["stop"]) == pytest.approx(20)
        assert abs(t["entry"] - t["target"]) == pytest.approx(60)
        assert t["quantity"] / 0.002 == pytest.approx(round(t["quantity"] / 0.002))
        assert t["planned_risk"] <= 100


def test_api_and_parser(monkeypatch):
    c = TestClient(app)
    d = spec()
    req = {"strategy": d, "data": {"source": "demo", "count": 600}}
    for path in ("/api/backtest", "/api/backtest/visual"):
        res = c.post(path, json=req)
        assert res.status_code == 200, res.text
        assert res.json()["instrument"]["source"] == "manual"
    assert c.post("/api/research/advanced", json=req).status_code == 200

    def ask(prompt):
        assert "Scheduled complete draft example" in prompt
        return agent._draft_example(agent.SCHEDULE_EXAMPLE)

    monkeypatch.setattr(agent, "ask_gemini", ask)
    res = c.post(
        "/api/strategy/parse",
        json={"text": "Explicit 5m UTC 12:00 schedule and tick size."},
    )
    assert res.status_code == 200 and res.json()["strategy"]["direction"] == "dynamic"


def test_explicit_market_required():
    d = spec()
    d["market"].pop("timeframe")
    with pytest.raises(ValueError, match="explicit symbol and timeframe"):
        Strategy.model_validate(d)


def test_midnight_entry_counts_new_utc_day():
    d = spec(schedule={"candle_open_time": "23:55"})
    rows = []
    for i in range(3 * 288):
        t = i * STEP
        close = 1001 if t % DAY == DAY - STEP else 1000
        rows.append(
            Candle(
                timestamp=t,
                open=1000,
                close=close,
                high=1100 if t % DAY == 0 else 1002,
                low=998,
                volume=1,
            )
        )
    r = run(Strategy.model_validate(d), rows, Settings(fee_bps=0, slippage_bps=0))
    assert [t["entry_timestamp"] for t in r["trades"]] == [DAY, 2 * DAY]
    assert all(t["exit_reason"] == "target" for t in r["trades"])
