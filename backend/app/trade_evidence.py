"""Native, bounded trade contexts from the exact fetched dataset. No disk or refetch."""

from bisect import bisect_left
from .schemas import INTERVAL_MS


def native_evidence(candles, trades, context=16, maximum=120, *, timeframe=None):
    timestamps = [c.timestamp for c in candles]
    selected = set()
    windows = []
    n = len(candles)
    for trade in trades:
        a = bisect_left(timestamps, trade["entry_timestamp"])
        b = bisect_left(timestamps, trade["exit_timestamp"])
        if not (
            0 <= a <= b < n
            and timestamps[a] == trade["entry_timestamp"]
            and timestamps[b] == trade["exit_timestamp"]
        ):
            raise ValueError("trade candle not found in execution dataset")
        lo = max(0, a - context)
        hi = min(n, b + context + 1)
        if timeframe is not None:
            # Include actual matched setup events, even if earlier than default entry context.
            for event in trade.get("events", {}).values():
                stamp = event.get(
                    "origin_timestamp",
                    event.get("pivot_timestamp", event.get("timestamp")),
                )
                if stamp is not None:
                    lo = min(
                        lo,
                        bisect_left(
                            timestamps,
                            max(
                                timestamps[0],
                                stamp
                                - 2 * INTERVAL_MS[event.get("timeframe", timeframe)],
                            ),
                        ),
                    )
        if timeframe is not None:
            # Align the outer context to UTC 4h boundaries (or native interval
            # if coarser), so higher-timeframe bars use complete native OHLC.
            step = INTERVAL_MS[timeframe]
            align = max(step, INTERVAL_MS["4h"])
            left = timestamps[lo] // align * align
            right = ((timestamps[hi - 1] + step + align - 1) // align) * align
            lo = bisect_left(timestamps, left)
            hi = bisect_left(timestamps, right)
            parts = [(lo, hi)]
        elif hi - lo <= maximum:
            parts = [(lo, hi)]
        else:
            parts = [(lo, min(n, a + context + 1)), (max(0, b - context), hi)]
        for l, h in parts:
            selected.update(range(l, h))
        windows.append({"parts": parts, "split": len(parts) > 1})
    # Deduplicate overlapping windows: native candle appears once in the payload.
    indices = sorted(selected)
    mapping = {i: j for j, i in enumerate(indices)}
    rows = []
    for i in indices:
        c = candles[i]
        rows.append([c.timestamp, c.open, c.high, c.low, c.close, c.volume])
    for window in windows:
        window["parts"] = [[mapping[l], mapping[h - 1] + 1] for l, h in window["parts"]]
    return {
        "columns": ["timestamp", "open", "high", "low", "close", "volume"],
        "rows": rows,
        "windows": windows,
        "native_timeframe": timeframe,
        "continuous": timeframe is not None,
        "note": (
            "Continuous original execution candles, UTC-aligned context; higher timeframe display only. No middle candles omitted."
            if timeframe
            else "Native execution candles. Long trades show separate entry and exit windows; middle bars omitted."
        )
        + " Exit timestamp identifies the execution bar, not exact intrabar time.",
    }
