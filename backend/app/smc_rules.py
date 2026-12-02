"""Causal SMC profiles. Price-action definitions, not institutional order data."""


def gap_geometry(first, middle, last, direction):
    side = 1 if direction == "bullish" else -1
    if side * (middle.close - middle.open) <= 0:
        return None
    bottom, top = (first.high, last.low) if side == 1 else (last.high, first.low)
    if top <= bottom:
        return None
    return {
        "zone": {"bottom": bottom, "top": top},
        "low": bottom,
        "high": top,
        "origin_timestamp": first.timestamp,
        "middle_timestamp": middle.timestamp,
        "gap_percent": 100 * (top - bottom) / bottom,
    }


def structure_leg(
    bars, direction, break_pivot, opposite_pivot, break_kind, require_fvg=False
):
    """Last opposing candle before the strongest valid impulse in the current leg.
    At most 20 bars back; never before a known opposite pivot. A retracement
    or doji is allowed after the impulse, but a close through the origin is not.
    Publish at the confirmed break, not at the earlier origin/impulse.
    """
    end = len(bars) - 1
    break_bar = bars[end]
    side = 1 if direction == "bullish" else -1
    start = max(0, end - 20, opposite_pivot[1] if opposite_pivot else 0)
    best = None
    origin_i = None
    for j in range(start, end + 1):
        bar = bars[j]
        body = side * (bar.close - bar.open)
        if body < 0:
            origin_i = j
            continue
        if body <= 0 or origin_i is None or j < 14:
            continue
        origin = bars[origin_i]
        edge = origin.high if side == 1 else origin.low
        invalid = origin.low if side == 1 else origin.high
        if side * (bar.close - edge) <= 0 or side * (break_bar.close - edge) <= 0:
            continue
        if any(side * (x.close - invalid) < 0 for x in bars[origin_i + 1 : end + 1]):
            continue
        baseline = sum(abs(x.close - x.open) for x in bars[j - 14 : j]) / 14
        if baseline <= 0:
            continue
        ratio = body / baseline
        if best is not None and (ratio, origin.timestamp) <= (
            best["displacement_ratio"],
            best["origin_timestamp"],
        ):
            continue
        gap = None
        # A directional three-bar imbalance that overlaps the impulse leg.
        if require_fvg:
            for k in range(max(origin_i + 2, j), end + 1):
                if k - 1 < j:
                    continue
                g = gap_geometry(*bars[k - 2 : k + 1], direction)
                if g:
                    gap = bars[k].timestamp
                    break
            if gap is None:
                continue
        best = {
            "zone": {"bottom": origin.low, "top": origin.high},
            "low": origin.low,
            "high": origin.high,
            "origin_timestamp": origin.timestamp,
            "origin_ohlc": {
                key: getattr(origin, key) for key in ("open", "high", "low", "close")
            },
            "break_level": break_pivot[0],
            "break_timestamp": break_bar.timestamp,
            "break_kind": break_kind,
            "break_pivot_timestamp": bars[break_pivot[1]].timestamp,
            "leg_start_timestamp": bars[start].timestamp,
            "impulse_timestamp": bar.timestamp,
            "impulse_close": bar.close,
            "displacement_ratio": ratio,
            "valid_origin": True,
            "profile": "structure_leg",
            "gap_timestamp": gap,
        }
    return best
