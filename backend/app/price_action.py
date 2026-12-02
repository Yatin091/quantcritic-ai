"""Streaming market structure. Pivots become visible only after right bars close."""

from .smc_rules import gap_geometry


class Structure:
    def __init__(self, length):
        self.n = length
        self.bars = []
        self.high = None
        self.low = None
        self.trend = None
        self.broken_high = None
        self.broken_low = None
        self.swept_high = None
        self.swept_low = None

    def update(self, c):
        self.bars.append(c)
        events = {}
        n = self.n
        i = len(self.bars) - 1

        def emit(name, direction, **data):
            events[(name, direction)] = data

        # Evaluate against previously known levels before publishing newly confirmed pivots.
        if self.high is not None:
            level, idx = self.high
            if c.high > level and c.close < level:
                fresh = self.broken_high != idx and self.swept_high != idx
                emit(
                    "liquidity_sweep",
                    "bearish",
                    high=c.high,
                    low=c.low,
                    level=level,
                    pivot_timestamp=self.bars[idx].timestamp,
                    pivot_confirmed_timestamp=self.bars[idx + n].timestamp,
                    fresh_pool=fresh,
                )
            if c.high > level:
                self.swept_high = idx
            if c.close > level and self.broken_high != idx:
                data = dict(
                    level=level,
                    pivot_timestamp=self.bars[idx].timestamp,
                    pivot_confirmed_timestamp=self.bars[idx + n].timestamp,
                    previous_trend=self.trend,
                )
                emit("breakout", "bullish", **data)
                emit("choch" if self.trend == "bearish" else "bos", "bullish", **data)
                self.trend = "bullish"
                self.broken_high = idx
        if self.low is not None:
            level, idx = self.low
            if c.low < level and c.close > level:
                fresh = self.broken_low != idx and self.swept_low != idx
                emit(
                    "liquidity_sweep",
                    "bullish",
                    low=c.low,
                    high=c.high,
                    level=level,
                    pivot_timestamp=self.bars[idx].timestamp,
                    pivot_confirmed_timestamp=self.bars[idx + n].timestamp,
                    fresh_pool=fresh,
                )
            if c.low < level:
                self.swept_low = idx
            if c.close < level and self.broken_low != idx:
                data = dict(
                    level=level,
                    pivot_timestamp=self.bars[idx].timestamp,
                    pivot_confirmed_timestamp=self.bars[idx + n].timestamp,
                    previous_trend=self.trend,
                )
                emit("breakout", "bearish", **data)
                emit("choch" if self.trend == "bullish" else "bos", "bearish", **data)
                self.trend = "bearish"
                self.broken_low = idx
        if i >= 2 * n:
            window = self.bars[-(2 * n + 1) :]
            p = window[n]
            others = window[:n] + window[n + 1 :]
            if all(p.high > x.high for x in others):
                if self.high and p.high != self.high[0]:
                    higher = p.high > self.high[0]
                    emit(
                        "higher_high" if higher else "lower_high",
                        "bullish" if higher else "bearish",
                        level=p.high,
                    )
                self.high = (p.high, i - n)
                emit("swing_high", "bullish", level=p.high)
                emit("swing_high", "bearish", level=p.high)
            if all(p.low < x.low for x in others):
                if self.low and p.low != self.low[0]:
                    higher = p.low > self.low[0]
                    emit(
                        "higher_low" if higher else "lower_low",
                        "bullish" if higher else "bearish",
                        level=p.low,
                    )
                self.low = (p.low, i - n)
                emit("swing_low", "bullish", level=p.low)
                emit("swing_low", "bearish", level=p.low)
        if i >= 2:
            first = self.bars[-3]
            if c.low > first.high:
                emit("fvg", "bullish", zone={"bottom": first.high, "top": c.low})
            if c.high < first.low:
                emit("fvg", "bearish", zone={"bottom": c.high, "top": first.low})
            for direction in ("bullish", "bearish"):
                gap = gap_geometry(first, self.bars[-2], c, direction)
                if gap:
                    emit("fvg_confirmed", direction, **gap)
        if i >= 1:
            p = self.bars[-2]
            if (
                p.close < p.open
                and c.close > c.open
                and c.open <= p.close
                and c.close >= p.open
            ):
                emit("engulfing", "bullish", low=c.low, high=c.high)
            if (
                p.close > p.open
                and c.close < c.open
                and c.open >= p.close
                and c.close <= p.open
            ):
                emit("engulfing", "bearish", low=c.low, high=c.high)
        if i >= 1:
            p = self.bars[-2]
            for direction in ("bullish", "bearish"):
                if c.high < p.high and c.low > p.low:
                    emit("inside_bar", direction, low=c.low, high=c.high)
                if (
                    c.high > p.high
                    and c.low < p.low
                    and (
                        c.close > c.open if direction == "bullish" else c.close < c.open
                    )
                ):
                    emit("outside_bar", direction, low=c.low, high=c.high)
                if c.high > c.low and abs(c.close - c.open) <= 0.1 * (c.high - c.low):
                    emit("doji", direction, low=c.low, high=c.high)
        for (name, direction), payload in events.items():
            if name == "fvg":
                payload.update(
                    low=payload["zone"]["bottom"], high=payload["zone"]["top"]
                )
        return events


def resolve(ref, context):
    key, field = ref[1:].split(".", 1)
    return context[key][field]


def wick_rejection(c, direction, fraction, require_body=True, max_opposite=None):
    span = c.high - c.low
    if span <= 0:
        return False
    wick = (
        min(c.open, c.close) - c.low
        if direction == "bullish"
        else c.high - max(c.open, c.close)
    )
    opposite = (
        c.high - max(c.open, c.close)
        if direction == "bullish"
        else min(c.open, c.close) - c.low
    )
    return (
        wick / span >= fraction
        and (
            not require_body
            or (c.close > c.open if direction == "bullish" else c.close < c.open)
        )
        and (max_opposite is None or opposite / span <= max_opposite)
    )


def touched(step, c, context):
    level = resolve(step.reference, context)
    if step.event == "zone_retest":
        bottom, top = level["bottom"], level["top"]
    else:
        tol = level * step.tolerance_percent / 100
        bottom, top = level - tol, level + tol
    return c.low <= top and c.high >= bottom


def match(step, events, c, context):
    if step.event == "rejection":
        return (
            {"low": c.low, "high": c.high}
            if wick_rejection(
                c,
                step.direction,
                step.wick_fraction,
                step.require_directional_body,
                step.max_opposite_wick_fraction,
            )
            else None
        )
    if step.event not in ("zone_retest", "level_retest"):
        key = step.event
        if step.event == "order_block" and step.ob_mode == "structure_leg":
            key = "order_block_leg_fvg" if step.ob_require_fvg else "order_block_leg"
        if step.event == "fvg" and step.fvg_mode == "confirmed_gap":
            key = "fvg_confirmed"
        found = events.get((key, step.direction))
        if (
            found is not None
            and step.event == "fvg"
            and step.fvg_mode == "confirmed_gap"
            and found["gap_percent"] < step.min_gap_percent
        ):
            return None
        if (
            found is not None
            and step.event == "order_block"
            and step.ob_mode == "structure_leg"
            and found["displacement_ratio"] < (step.min_displacement_ratio or 1.5)
        ):
            return None
        if (
            found is not None
            and step.event == "liquidity_sweep"
            and step.sweep_mode == "fresh_pool"
            and not found.get("fresh_pool")
        ):
            return None
        if (
            found is not None
            and step.event == "order_block"
            and step.ob_mode == "confirmed_impulse"
        ):
            if not found.get("valid_impulse") or (
                found.get("displacement_ratio") or 0
            ) < (step.min_displacement_ratio or 1.5):
                return None
        if found is not None and step.event == "order_block" and step.ob_zone == "body":
            found = dict(found)
            origin = found["origin_ohlc"]
            lo, hi = sorted((origin["open"], origin["close"]))
            found.update(zone={"bottom": lo, "top": hi}, low=lo, high=hi)
        if (
            found is not None
            and step.min_displacement_ratio is not None
            and (
                (found.get("displacement_ratio") or 0) < step.min_displacement_ratio
                or not found.get("valid_origin")
            )
        ):
            return None
        return found
    level = resolve(step.reference, context)
    if step.event == "zone_retest":
        bottom, top = level["bottom"], level["top"]
    else:
        tol = level * step.tolerance_percent / 100
        bottom, top = level - tol, level + tol
    if c.low > top or c.high < bottom:
        return None
    if step.confirmation == "directional_close":
        if step.direction == "bullish" and not (c.close > c.open and c.close >= top):
            return None
        if step.direction == "bearish" and not (c.close < c.open and c.close <= bottom):
            return None
    if step.confirmation == "wick_rejection" and step.close_outside_zone:
        if step.direction == "bullish" and c.close < top:
            return None
        if step.direction == "bearish" and c.close > bottom:
            return None
    if step.confirmation == "wick_rejection" and not wick_rejection(
        c,
        step.direction,
        step.wick_fraction,
        step.require_directional_body,
        step.max_opposite_wick_fraction,
    ):
        return None
    return {"low": c.low, "high": c.high}


class Sequence:
    def __init__(self, strategy):
        self.strategy = strategy
        self.reset()

    def reset(self):
        self.index = 0
        self.context = {}
        self.last = None

    def advance(self, i, c, events):
        s = self.strategy
        if not s.sequence:
            return {}
        if self.index >= len(s.sequence):
            self.reset()
        if self.index and i - self.last > s.sequence[self.index].within_bars:
            self.reset()
        if (
            s.invalidation
            and s.invalidation.reference[1:].split(".")[0] in self.context
        ):
            x = resolve(s.invalidation.reference, self.context)
            if (s.invalidation.condition == "close_below" and c.close < x) or (
                s.invalidation.condition == "close_above" and c.close > x
            ):
                self.reset()
        step = s.sequence[self.index]
        found = match(step, events, c, self.context)
        if found is None:
            if step.first_touch_only and touched(step, c, self.context):
                self.reset()
            return None
        self.context[step.id] = dict(found, bar=i, timestamp=c.timestamp)
        self.index += 1
        self.last = i
        if self.index == len(s.sequence):
            result = self.context
            self.reset()
            return result
        return None
