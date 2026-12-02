from datetime import date, timedelta
import hashlib, io, zipfile
import numpy as np
import pandas as pd
import pytest
from app import history as h
from app.schemas import DataRequest, Market

D = date(2024, 1, 1)
S = h.ms(D)


def frame(n=1440, start=S):
    return pd.DataFrame(
        {
            "timestamp": start + np.arange(n) * 60000,
            "open": 100.0,
            "high": 102.0,
            "low": 99.0,
            "close": 101.0,
            "volume": 2.0,
        }
    )


def archive(f, header=False):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("sample.csv", f.to_csv(index=False, header=header))
    return b.getvalue()


@pytest.mark.parametrize("header", [True, False])
def test_decode(header):
    f = frame()
    b = archive(f, header)
    pd.testing.assert_frame_equal(
        h.decode_zip(b, hashlib.sha256(b).hexdigest(), S, S + h.DAY), f
    )


def test_checksum():
    with pytest.raises(ValueError, match="SHA-256"):
        h.decode_zip(archive(frame()), "0" * 64, S, S + h.DAY)


@pytest.mark.parametrize(
    "kind", ["gap", "duplicate", "nan", "bad_ohlc", "fractional_timestamp"]
)
def test_validation(kind):
    f = frame()
    if kind == "gap":
        f = f.drop(5)
    if kind == "duplicate":
        f.loc[5, "timestamp"] = f.loc[4, "timestamp"]
    if kind == "nan":
        f.loc[5, "volume"] = np.nan
    if kind == "bad_ohlc":
        f.loc[5, "high"] = 80
    if kind == "fractional_timestamp":
        f["timestamp"] = f.timestamp.astype(float)
        f.loc[5, "timestamp"] += 0.5
    with pytest.raises(ValueError):
        h.validate_frame(f, S, S + h.DAY)


def test_aggregate():
    f = frame(15)
    f.loc[0, "open"] = 99.5
    f.loc[14, "close"] = 101.5
    f.loc[8, "high"] = 110
    f.loc[4, "low"] = 90
    assert h.aggregate(f, 900000).iloc[0].to_dict() == {
        "timestamp": S,
        "open": 99.5,
        "high": 110.0,
        "low": 90.0,
        "close": 101.5,
        "volume": 30.0,
    }


def test_cache_request():
    assert (
        DataRequest(
            source="binance_cache", start_ms=S, end_ms=S + h.DAY, count=70080
        ).count
        == 70080
    )
    with pytest.raises(ValueError):
        DataRequest(count=70080)
    with pytest.raises(ValueError):
        DataRequest(source="binance_cache")


def test_cached_read_and_slice(monkeypatch):
    monkeypatch.setattr(h, "read_day", lambda symbol, day, root: frame(start=h.ms(day)))
    req = DataRequest(
        source="binance_cache",
        start_ms=S + 23 * 3600000,
        end_ms=S + h.DAY + 3600000,
        count=50,
    )
    candles = h.load_cached(Market(timeframe="15m"), req)
    assert (
        len(candles) == 8
        and candles[0].timestamp == req.start_ms
        and candles[-1].timestamp == req.end_ms - 900000
    )


def test_missing_cache(tmp_path):
    with pytest.raises(ValueError, match="Missing cached day"):
        h.read_day("BTCUSDT", D, tmp_path)


def test_sync_and_resume(monkeypatch, tmp_path):
    stored = {}
    calls = []
    monkeypatch.setattr(
        h,
        "download_archive",
        lambda client, symbol, start, end, monthly: (
            calls.append(monthly) or frame((end - start).days * 1440, h.ms(start))
        ),
    )

    def write(symbol, day, f, root):
        stored[day] = f.copy()
        p = h.partition(symbol, day, root)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.touch()

    monkeypatch.setattr(h, "write_day", write)
    monkeypatch.setattr(h, "read_day", lambda symbol, day, root: stored[day])
    end = D + timedelta(days=2)
    a = h.sync("BTCUSDT", D, end, tmp_path, object(), lambda x: None)
    b = h.sync("BTCUSDT", D, end, tmp_path, object(), lambda x: None)
    assert a == b and a["candles"] == 2880 and calls == [True]


def test_parquet_roundtrip(tmp_path):
    pytest.importorskip("pyarrow")
    h.write_day("BTCUSDT", D, frame(), tmp_path)
    pd.testing.assert_frame_equal(h.read_day("BTCUSDT", D, tmp_path), frame())


def test_rest_fallback(monkeypatch, tmp_path):
    stored = {}
    calls = []
    monkeypatch.setattr(
        h,
        "download_archive",
        lambda client, symbol, start, end, monthly: calls.append(monthly) or None,
    )
    monkeypatch.setattr(
        h, "download_rest_day", lambda client, symbol, day: frame(start=h.ms(day))
    )

    def write(symbol, day, f, root):
        stored[day] = f

    monkeypatch.setattr(h, "write_day", write)
    monkeypatch.setattr(h, "read_day", lambda symbol, day, root: stored[day])
    result = h.sync(
        "BTCUSDT", D, D + timedelta(days=1), tmp_path, object(), lambda x: None
    )
    assert calls == [True, False] and result["candles"] == 1440


def test_market_data_dispatch(monkeypatch):
    from app.market_data import fetch

    monkeypatch.setattr(h, "read_day", lambda symbol, day, root: frame(start=h.ms(day)))
    req = DataRequest(source="binance_cache", start_ms=S, end_ms=S + h.DAY, count=100)
    candles = fetch(Market(timeframe="15m"), req)
    assert len(candles) == 96
