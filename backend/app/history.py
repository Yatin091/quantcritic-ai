"""UTC daily partitions of Binance USDT-M 1m OHLCV. No implicit network on reads."""

from __future__ import annotations
import argparse
import hashlib
import io
import json
import os
import re
import tempfile
import zipfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import httpx
import numpy as np
import pandas as pd

from .schemas import Candle, Market, INTERVAL_MS

BASE = "https://data.binance.vision/data/futures/um"
REST = "https://fapi.binance.com/fapi/v1/klines"
DAY = 86_400_000
MINUTE = 60_000
COLS = ["timestamp", "open", "high", "low", "close", "volume"]


def root_path():
    return Path(
        os.environ.get(
            "QUANTCRITIC_DATA_DIR",
            str(Path(__file__).resolve().parents[2] / "data" / "market"),
        )
    ).expanduser()


def ms(day):
    return int(
        datetime.combine(day, datetime.min.time(), tzinfo=timezone.utc).timestamp()
        * 1000
    )


def utc_day(timestamp):
    return datetime.fromtimestamp(timestamp / 1000, tz=timezone.utc).date()


def days(start, end):
    return [start + timedelta(days=i) for i in range((end - start).days)]


def partition(symbol, day, root=None):
    Market(symbol=symbol)
    return (
        (Path(root) if root is not None else root_path())
        / "binance_um"
        / symbol
        / "1m"
        / day.strftime("%Y-%m")
        / f"{day.isoformat()}.parquet"
    )


def validate_frame(frame, start, end, step=MINUTE):
    if list(frame.columns) != COLS:
        raise ValueError("Unexpected OHLCV columns")
    ts = pd.to_numeric(frame["timestamp"], errors="raise").to_numpy()
    expected = np.arange(start, end, step, dtype=np.int64)
    if not np.array_equal(ts, expected):
        raise ValueError(
            f"Incomplete, duplicate, misaligned or out-of-order candles: expected {len(expected)}, got {len(ts)}"
        )
    values = frame[COLS[1:]].to_numpy(dtype=np.float64)
    if not np.isfinite(values).all():
        raise ValueError("Non-finite OHLCV values")
    o, h, l, c, v = values.T
    if (
        (values[:, :4] <= 0).any()
        or (v < 0).any()
        or (h < np.maximum.reduce([o, l, c])).any()
        or (l > np.minimum(o, c)).any()
    ):
        raise ValueError("Invalid OHLCV values")
    return frame.astype({"timestamp": "int64", **{k: "float64" for k in COLS[1:]}})


def decode_zip(blob, checksum, start, end):
    digest = hashlib.sha256(blob).hexdigest()
    expected = checksum.split()[0].lower() if checksum.split() else ""
    if not re.fullmatch(r"[0-9a-f]{64}", expected) or digest != expected:
        raise ValueError("Binance archive SHA-256 mismatch")
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        members = [
            x for x in z.infolist() if not x.is_dir() and x.filename.endswith(".csv")
        ]
        if len(members) != 1 or members[0].file_size > 100_000_000:
            raise ValueError("Unexpected archive contents")
        with z.open(members[0]) as f:
            df = pd.read_csv(
                f, header=None, usecols=list(range(6)), names=COLS, dtype=str
            )
    if len(df) and str(df.iloc[0]["timestamp"]).strip().lower() in {
        "open_time",
        "open time",
        "opentime",
        "timestamp",
    }:
        df = df.iloc[1:]
    df = df.reset_index(drop=True).apply(pd.to_numeric, errors="raise")
    return validate_frame(df, start, end)


def download_archive(client, symbol, start, end, monthly):
    label = start.strftime("%Y-%m" if monthly else "%Y-%m-%d")
    kind = "monthly" if monthly else "daily"
    url = f"{BASE}/{kind}/klines/{symbol}/1m/{symbol}-1m-{label}.zip"
    response = client.get(url)
    if response.status_code == 404:
        return None
    response.raise_for_status()
    checksum = client.get(url + ".CHECKSUM")
    checksum.raise_for_status()
    return decode_zip(response.content, checksum.text, ms(start), ms(end))


def download_rest_day(client, symbol, day):
    start, end = ms(day), ms(day + timedelta(days=1))
    rows = []
    for cursor in range(start, end, 500 * MINUTE):
        until = min(end, cursor + 500 * MINUTE)
        response = client.get(
            REST,
            params={
                "symbol": symbol,
                "interval": "1m",
                "startTime": cursor,
                "endTime": until - 1,
                "limit": 500,
            },
        )
        response.raise_for_status()
        batch = response.json()
        if not isinstance(batch, list):
            raise ValueError("Unexpected Binance REST response")
        rows.extend(r[:6] for r in batch)
    frame = pd.DataFrame(rows, columns=COLS).apply(pd.to_numeric, errors="raise")
    return validate_frame(frame, start, end)


def read_day(symbol, day, root=None):
    path = partition(symbol, day, root)
    if not path.is_file():
        raise ValueError(
            f"Missing cached day {symbol} {day}; run app.history sync first"
        )
    return validate_frame(
        pd.read_parquet(path, engine="pyarrow"), ms(day), ms(day + timedelta(days=1))
    )


def write_day(symbol, day, frame, root=None):
    frame = validate_frame(frame, ms(day), ms(day + timedelta(days=1)))
    path = partition(symbol, day, root)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(suffix=".parquet", dir=path.parent)
    os.close(fd)
    try:
        frame.to_parquet(temp, index=False, engine="pyarrow", compression="zstd")
        os.replace(temp, path)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


def check_dates(start, end):
    if start >= end or end > datetime.now(timezone.utc).date():
        raise ValueError(
            "Use an ordered UTC date range ending at or before today (exclusive)"
        )


def sync(symbol, start, end, root=None, client=None, progress=print):
    Market(symbol=symbol)
    check_dates(start, end)
    if client is None:
        with httpx.Client(
            timeout=60, follow_redirects=True, transport=httpx.HTTPTransport(retries=2)
        ) as client:
            return sync(symbol, start, end, root, client, progress)
    groups = {}
    for day in days(start, end):
        if partition(symbol, day, root).exists():
            read_day(symbol, day, root)  # fail loudly on damaged cache
        else:
            groups.setdefault(day.replace(day=1), []).append(day)
    for month, missing in groups.items():
        following = (month.replace(day=28) + timedelta(days=4)).replace(day=1)
        frame = None
        if following <= datetime.now(timezone.utc).date():
            frame = download_archive(client, symbol, month, following, True)
        if frame is not None:
            for day in missing:
                offset = (day - month).days * 1440
                write_day(
                    symbol,
                    day,
                    frame.iloc[offset : offset + 1440].reset_index(drop=True),
                    root,
                )
            progress(
                f"{symbol} {month:%Y-%m}: {len(missing)} days from verified monthly archive"
            )
        else:
            for day in missing:
                daily = download_archive(
                    client, symbol, day, day + timedelta(days=1), False
                )
                source = "verified daily archive"
                if daily is None:
                    daily = download_rest_day(client, symbol, day)
                    source = "REST (coverage checked)"
                write_day(symbol, day, daily, root)
                progress(f"{symbol} {day}: {source}")
    return verify(symbol, start, end, root)


def verify(symbol, start, end, root=None):
    check_dates(start, end)
    digest = hashlib.sha256()
    count = 0
    for day in days(start, end):
        f = read_day(symbol, day, root)
        digest.update(f.timestamp.to_numpy(dtype="<i8").tobytes())
        digest.update(f[COLS[1:]].to_numpy(dtype="<f8").tobytes(order="C"))
        count += len(f)
    return {
        "source": "binance_cache",
        "symbol": symbol,
        "base_timeframe": "1m",
        "start_utc": str(start),
        "end_utc_exclusive": str(end),
        "days": (end - start).days,
        "candles": count,
        "expected_candles": (end - start).days * 1440,
        "dataset_sha256": digest.hexdigest(),
        "complete": True,
    }


def aggregate(frame, step):
    if step == MINUTE:
        return frame
    grouped = frame.assign(timestamp=(frame.timestamp // step) * step).groupby(
        "timestamp", sort=True
    )
    return grouped.agg(
        open=("open", "first"),
        high=("high", "max"),
        low=("low", "min"),
        close=("close", "last"),
        volume=("volume", "sum"),
    ).reset_index()[COLS]


def load_cached(market, request, root=None):
    start, end = request.start_ms, request.end_ms
    step = INTERVAL_MS[market.timeframe]
    if start % step or end % step:
        raise ValueError("Cached range must align to UTC timeframe")
    if end > ms(datetime.now(timezone.utc).date()):
        raise ValueError("Cache serves completed UTC days only")
    expected = (end - start) // step
    if expected > request.count:
        raise ValueError(
            f"Request needs {expected} candles; increase count or choose a higher timeframe"
        )
    if expected < 2:
        raise ValueError("At least two candles required")
    frames = []
    for day in days(utc_day(start), utc_day(end - 1) + timedelta(days=1)):
        frames.append(aggregate(read_day(market.symbol, day, root), step))
    frame = pd.concat(frames, ignore_index=True)
    frame = frame[(frame.timestamp >= start) & (frame.timestamp < end)]
    frame = validate_frame(frame, start, end, step)
    return [Candle(**row) for row in frame.to_dict("records")]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("command", choices=["sync", "verify"])
    p.add_argument("--symbol", default="BTCUSDT")
    p.add_argument("--start", type=date.fromisoformat, required=True)
    p.add_argument(
        "--end", type=date.fromisoformat, required=True, help="Exclusive UTC date"
    )
    args = p.parse_args()
    action = sync if args.command == "sync" else verify
    print(json.dumps(action(args.symbol, args.start, args.end), indent=2))


if __name__ == "__main__":
    main()
