import json
from pathlib import Path
from fastapi.testclient import TestClient
from app.main import app
from app.visual import candle_preview, equity_preview
from app.schemas import Candle


def test_visual_route():
    req = json.loads(
        (Path(__file__).resolve().parents[1] / "examples/mtf_demo.json").read_text()
    )
    req["data"]["count"] = 600
    res = TestClient(app).post("/api/backtest/visual", json=req)
    assert res.status_code == 200, res.text
    d = res.json()
    assert d["candle_count"] == 600 and len(d["chart"]["candles"]) == 600
    assert d["chart"]["stride"] == 1 and len(d["dataset"]["sha256"]) == 64
    assert d["metrics"]["total_trades"] == len(d["trades"])
    old = TestClient(app).post("/api/backtest", json=req).json()
    assert old["metrics"] == d["metrics"] and old["trades"] == d["trades"]


def test_preview_ohlc():
    cs = [
        Candle(
            timestamp=i * 60000,
            open=10 + i,
            high=12 + i,
            low=9 + i,
            close=11 + i,
            volume=2,
        )
        for i in range(7)
    ]
    rows, stride = candle_preview(cs, 3)
    assert stride == 3 and len(rows) == 3
    assert rows[0] == dict(timestamp=0, open=10, high=14, low=9, close=13, volume=6)
    assert rows[-1]["close"] == 17


def test_equity_preview_preserves_full_drawdown():
    rows = [{"timestamp": i, "equity": 100 if i != 123 else 20} for i in range(500)]
    out = equity_preview(rows, 100, 50)
    assert len(out) <= 50 and out[0]["timestamp"] == 0 and out[-1]["timestamp"] == 499
    assert max(r["drawdown_pct"] for r in out) == 80
