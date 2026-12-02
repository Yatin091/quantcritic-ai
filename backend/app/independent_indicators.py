"""Reference EMA/SMA calculations using scalar recurrence and completed UTC buckets.
Independent of pandas indicators and the production Timeline implementation.
Only EMA/SMA are supported here; other indicator families remain out of scope.
"""

from collections import deque
from .schemas import INTERVAL_MS


def reference_features(strategy, candles):
    base = INTERVAL_MS[strategy.market.timeframe]
    out = {
        name: [getattr(c, name) for c in candles]
        for name in ("open", "high", "low", "close", "volume")
    }
    for ind in strategy.indicators:
        if ind.type not in ("EMA", "SMA"):
            raise ValueError("reference supports EMA/SMA only")
        period = ind.period
        interval = INTERVAL_MS[ind.timeframe or strategy.market.timeframe]
        size = interval // base
        window = deque(maxlen=period)
        ema = None
        value = float("nan")
        seq = []
        bucket = None
        count = 0
        start = None
        for c in candles:
            b = c.timestamp // interval
            if b != bucket:
                bucket = b
                count = 0
                start = c.timestamp
            count += 1
            if (
                (c.timestamp + base) % interval == 0
                and count == size
                and start == bucket * interval
            ):
                window.append(c.close)
                alpha = 2 / (period + 1)
                ema = c.close if ema is None else (1 - alpha) * ema + alpha * c.close
                if len(window) == period:
                    value = ema if ind.type == "EMA" else sum(window) / period
            seq.append(value)
        out[ind.id] = seq
    return out
