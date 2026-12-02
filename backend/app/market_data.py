"""Exchange adapters and reproducible synthetic data. Never silently substitute data."""

from datetime import datetime, timezone
import time
import httpx
import numpy as np
from .schemas import Candle, DataRequest, Market, INTERVAL_MS


def demo(market, count=2000):
    rng = np.random.default_rng(42)
    price = 100.0
    result = []
    step = INTERVAL_MS[market.timeframe]
    start = 1704067200000
    for i in range(count):
        drift = 0.0012 if (i // 180) % 3 == 0 else -0.001 if (i // 180) % 3 == 1 else 0
        close = price * np.exp(drift + rng.normal(0, 0.007))
        high = max(price, close) * (1 + rng.uniform(0.0001, 0.004))
        low = min(price, close) * (1 - rng.uniform(0.0001, 0.004))
        result.append(
            Candle(
                timestamp=start + i * step,
                open=price,
                high=high,
                low=low,
                close=close,
                volume=float(rng.lognormal(6, 0.5)),
            )
        )
        price = close
    return result


def validate(candles, market):
    if len(candles) < 2:
        raise ValueError("at least two candles required")
    step = INTERVAL_MS[market.timeframe]
    for a, b in zip(candles, candles[1:]):
        if b.timestamp - a.timestamp != step:
            raise ValueError(
                "candles must be chronological, unique, and contiguous for timeframe"
            )
    if any(c.timestamp % step for c in candles):
        raise ValueError("timestamps must align with UTC timeframe boundaries")
    return candles


def fetch(market: Market, request: DataRequest):
    if request.source == "binance_cache":
        from .history import load_cached

        return validate(load_cached(market, request), market)
    if request.source == "demo":
        return validate(demo(market, request.count), market)
    if request.source == "inline":
        return validate(request.candles, market)
    step = INTERVAL_MS[market.timeframe]
    start = request.start_ms
    end = request.end_ms
    if start % step or end % step:
        raise ValueError("exchange start/end must align to timeframe")
    if end > int(time.time() * 1000) // step * step:
        raise ValueError("end must exclude incomplete candles")
    if (end - start) // step > request.count:
        raise ValueError(
            "requested range exceeds count cap; increase count or shorten range"
        )
    rows = {}
    cursor = start
    with httpx.Client(timeout=20) as client:
        while cursor < end:
            until = min(end, cursor + 500 * step)
            if request.source == "binance":
                resp = client.get(
                    "https://fapi.binance.com/fapi/v1/klines",
                    params={
                        "symbol": market.symbol,
                        "interval": market.timeframe,
                        "startTime": cursor,
                        "endTime": until - 1,
                        "limit": 500,
                    },
                )
                resp.raise_for_status()
                batch = resp.json()
            else:
                interval = {
                    "1m": "1",
                    "5m": "5",
                    "15m": "15",
                    "30m": "30",
                    "1h": "60",
                    "4h": "240",
                    "1d": "D",
                }[market.timeframe]
                resp = client.get(
                    "https://api.bybit.com/v5/market/kline",
                    params={
                        "category": "linear",
                        "symbol": market.symbol,
                        "interval": interval,
                        "start": cursor,
                        "end": until - 1,
                        "limit": 500,
                    },
                )
                resp.raise_for_status()
                payload = resp.json()
                if payload.get("retCode") != 0:
                    raise ValueError("Bybit returned an API error")
                batch = payload["result"]["list"]
            for r in batch:
                ts = int(r[0])
                if cursor <= ts < until:
                    rows[ts] = Candle(
                        timestamp=ts,
                        open=r[1],
                        high=r[2],
                        low=r[3],
                        close=r[4],
                        volume=r[5],
                    )
            cursor = until
            time.sleep(0.1)
    result = [rows[k] for k in sorted(rows)]
    if len(result) != (end - start) // step:
        raise ValueError(
            "exchange returned incomplete coverage; choose a listed symbol and valid date range"
        )
    return validate(result, market)
