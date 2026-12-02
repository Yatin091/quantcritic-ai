"""In-memory, close-aligned multi-timeframe execution; no network or disk access."""

from collections import defaultdict
import numpy as np
import pandas as pd
from .schemas import Candle, INTERVAL_MS, indicator_keys, referenced_htf_fields
from .indicators import features
from .price_action import Structure, match, resolve, touched
from .smc_rules import structure_leg

ADVANCED_EVENTS = {
    "order_block",
    "equal_highs",
    "equal_lows",
    "displacement",
    "double_top",
    "double_bottom",
}
STRUCTURE_INDICATORS = {"STRUCTURE_BIAS", "RANGE_POSITION"}


def invalidations(strategy):
    return [
        x
        for x in (
            [strategy.setups.long.invalidation, strategy.setups.short.invalidation]
            if strategy.setups
            else [strategy.invalidation]
        )
        if x is not None
    ]


def parallel_tracking(strategy):
    return bool(strategy.all_steps()) and (
        strategy.setup_tracking == "parallel"
        or (
            strategy.setup_tracking == "auto"
            and any(
                x.ob_mode == "structure_leg"
                or x.sweep_mode == "fresh_pool"
                or x.fvg_mode == "confirmed_gap"
                for x in strategy.all_steps()
            )
        )
    )


def needs_timeline(strategy):
    return (
        parallel_tracking(strategy)
        or bool(referenced_htf_fields(strategy))
        or any(x.timeframe is not None for x in invalidations(strategy))
        or any(
            x.timeframe is not None or x.type in STRUCTURE_INDICATORS
            for x in strategy.indicators
        )
        or any(
            x.timeframe is not None
            or x.event in ADVANCED_EVENTS
            or (x.event == "fvg" and x.fvg_mode == "confirmed_gap")
            for x in strategy.all_steps()
        )
    )


def aggregate(candles, base_ms, target_ms):
    """Drop partial UTC buckets at both ends. Input is already validated by run()."""
    if target_ms < base_ms or target_ms % base_ms:
        raise ValueError("invalid aggregation interval")
    if base_ms == target_ms:
        return candles
    size = target_ms // base_ms
    start = (-candles[0].timestamp % target_ms) // base_ms
    result = []
    for i in range(start, len(candles) - size + 1, size):
        group = candles[i : i + size]
        result.append(
            Candle(
                timestamp=group[0].timestamp,
                open=group[0].open,
                high=max(c.high for c in group),
                low=min(c.low for c in group),
                close=group[-1].close,
                volume=sum(c.volume for c in group),
            )
        )
    return result


class AdvancedStructure(Structure):
    """Explicit research definitions; not universal SMC/ICT interpretations."""

    def __init__(self, length, leg_modes=(False, True)):
        super().__init__(length)
        self.leg_modes = leg_modes

    def update(self, c):
        old_high, old_low = self.high, self.low
        events = super().update(c)
        for name, direction, previous, current in (
            ("equal_highs", "bearish", old_high, self.high),
            ("equal_lows", "bullish", old_low, self.low),
        ):
            if previous is not None and current is not None and previous != current:
                if abs(current[0] - previous[0]) / previous[0] <= 0.001:
                    events[(name, direction)] = {
                        "level": (previous[0] + current[0]) / 2
                    }
                    events[
                        (
                            "double_top" if name == "equal_highs" else "double_bottom",
                            direction,
                        )
                    ] = {
                        "low": min(previous[0], current[0]),
                        "high": max(previous[0], current[0]),
                    }
        for direction in ("bullish", "bearish"):
            side = 1 if direction == "bullish" else -1
            if ("bos", direction) in events or ("choch", direction) in events:
                kind = "bos" if ("bos", direction) in events else "choch"
                pivot, opposite = (
                    (old_high, old_low) if side == 1 else (old_low, old_high)
                )
                for need_gap in self.leg_modes:
                    key = "order_block_leg_fvg" if need_gap else "order_block_leg"
                    candidate = structure_leg(
                        self.bars, direction, pivot, opposite, kind, need_gap
                    )
                    if candidate is not None:
                        events[(key, direction)] = candidate
                for prior in reversed(self.bars[-11:-1]):
                    if side * (prior.close - prior.open) < 0:
                        baseline = (
                            sum(abs(x.close - x.open) for x in self.bars[-15:-1]) / 14
                            if len(self.bars) >= 15
                            else 0
                        )
                        ratio = (
                            side * (c.close - c.open) / baseline
                            if baseline > 0
                            else None
                        )
                        between = [
                            x
                            for x in self.bars[-11:-1]
                            if x.timestamp > prior.timestamp
                        ]
                        valid = (
                            c.close > prior.high if side == 1 else c.close < prior.low
                        ) and all(
                            (
                                x.close >= prior.low
                                if side == 1
                                else x.close <= prior.high
                            )
                            for x in between
                        )
                        # Require an uninterrupted directional impulse from the final opposing candle.
                        # A doji or intervening opposite body is not a new valid displacement leg.
                        impulse = valid and all(
                            side * (x.close - x.open) > 0 for x in between + [c]
                        )
                        level = events.get(
                            ("bos", direction), events.get(("choch", direction))
                        )["level"]
                        events[("order_block", direction)] = {
                            "zone": {"bottom": prior.low, "top": prior.high},
                            "low": prior.low,
                            "high": prior.high,
                            "origin_timestamp": prior.timestamp,
                            "origin_ohlc": {
                                "open": prior.open,
                                "high": prior.high,
                                "low": prior.low,
                                "close": prior.close,
                            },
                            "break_level": level,
                            "break_timestamp": c.timestamp,
                            "displacement_ratio": ratio,
                            "valid_origin": valid,
                            "valid_impulse": impulse,
                        }
                        break
            if len(self.bars) >= 15:
                baseline = sum(abs(x.close - x.open) for x in self.bars[-15:-1]) / 14
                if baseline > 0 and side * (c.close - c.open) >= 1.5 * baseline:
                    events[("displacement", direction)] = {"low": c.low, "high": c.high}
        return events


class Timeline:
    def __init__(self, strategy, candles):
        self.strategy = strategy
        self.base = strategy.market.timeframe
        self.base_ms = INTERVAL_MS[self.base]
        self.closes = np.array(
            [c.timestamp + self.base_ms for c in candles], dtype=np.int64
        )
        tfs = {self.base} | {
            x.timeframe or self.base
            for x in [
                *strategy.indicators,
                *strategy.all_steps(),
                *invalidations(strategy),
            ]
        }
        self.htf_fields = referenced_htf_fields(strategy)
        tfs.update(key.rsplit("_", 1)[1] for key in self.htf_fields)
        self.series = {
            tf: aggregate(candles, self.base_ms, INTERVAL_MS[tf]) for tf in tfs
        }
        self.ends = {
            tf: np.array([c.timestamp + INTERVAL_MS[tf] for c in bars], dtype=np.int64)
            for tf, bars in self.series.items()
        }
        self.states = {
            tf: AdvancedStructure(
                strategy.swing_length,
                tuple(
                    sorted(
                        {
                            x.ob_require_fvg
                            for x in strategy.all_steps()
                            if x.event == "order_block"
                            and x.ob_mode == "structure_leg"
                            and (x.timeframe or self.base) == tf
                        }
                    )
                ),
            )
            if any(
                x.event in ADVANCED_EVENTS and (x.timeframe or self.base) == tf
                for x in strategy.all_steps()
            )
            else Structure(strategy.swing_length)
            for tf in tfs
        }
        self.pointers = {tf: 0 for tf in tfs}

    def features(self, base_df):
        out = {
            k: base_df[k].to_numpy(float)
            for k in ("open", "high", "low", "close", "volume")
        }
        groups = defaultdict(list)
        for ind in self.strategy.indicators:
            groups[ind.timeframe or self.base].append(ind)
        for tf, inds in groups.items():
            bars = self.series[tf]
            regular = [x for x in inds if x.type not in STRUCTURE_INDICATORS]
            special = [x for x in inds if x.type in STRUCTURE_INDICATORS]
            local = {}
            if bars and regular:
                frame = (
                    base_df
                    if tf == self.base
                    else pd.DataFrame([c.model_dump() for c in bars])
                )
                vals = features(
                    frame, self.strategy.model_copy(update={"indicators": regular})
                )
                for x in regular:
                    for key in indicator_keys(x):
                        local[key] = vals[key]
            if special:
                state = Structure(self.strategy.swing_length)
                bias = []
                ranges = []
                for c in bars:
                    state.update(c)
                    bias.append(
                        1.0
                        if state.trend == "bullish"
                        else -1.0
                        if state.trend == "bearish"
                        else np.nan
                    )
                    hi = state.high[0] if state.high else None
                    lo = state.low[0] if state.low else None
                    ranges.append(
                        (c.close - lo) / (hi - lo)
                        if hi is not None and lo is not None and hi > lo
                        else np.nan
                    )
                for x in special:
                    local[x.id] = np.asarray(
                        bias if x.type == "STRUCTURE_BIAS" else ranges, dtype=float
                    )
            for x in regular:
                for key in indicator_keys(x):
                    if key not in local:
                        local[key] = np.array([], dtype=float)
            # Last completed HTF bar at execution candle CLOSE, never at its OPEN.
            idx = np.searchsorted(self.ends[tf], self.closes, side="right") - 1
            valid = idx >= 0
            for key, values in local.items():
                aligned = np.full(len(self.closes), np.nan)
                if len(values):
                    aligned[valid] = values[idx[valid]]
                out[key] = aligned
        for key in self.htf_fields:
            field, tf = key.rsplit("_", 1)
            idx = np.searchsorted(self.ends[tf], self.closes, side="right") - 1
            valid = idx >= 0
            aligned = np.full(len(self.closes), np.nan)
            values = np.asarray(
                [getattr(c, field) for c in self.series[tf]], dtype=float
            )
            if len(values):
                aligned[valid] = values[idx[valid]]
            out[key] = aligned
        return out

    def update(self, i, c):
        now = c.timestamp + self.base_ms
        result = {}
        for tf, bars in self.series.items():
            p = self.pointers[tf]
            if p < len(bars) and self.ends[tf][p] == now:
                bar = bars[p]
                events = self.states[tf].update(bar)
                result[tf] = (bar, events)
                self.pointers[tf] = p + 1
        return result


class MultiSequence:
    """Each stage consumes only a fresh close of its own timeframe."""

    def __init__(self, strategy, *, reseed=True):
        self.strategy = strategy
        self.base = strategy.market.timeframe
        self.seen_origins = set()
        self.reseed = reseed
        self.reset()

    def reset(self):
        self.index = 0
        self.context = {}
        self.last_close = None

    def advance(self, i, c, events):
        s = self.strategy
        if not s.sequence:
            return {}
        now = c.timestamp + INTERVAL_MS[self.base]
        was_active = bool(self.index)
        if self.index:
            step = s.sequence[self.index]
            width = INTERVAL_MS[step.timeframe or self.base]
            # Count target-timeframe close boundaries since prior event, exclusive of it.
            if now // width - self.last_close // width > step.within_bars:
                self.reset()
        if (
            s.invalidation
            and s.invalidation.reference[1:].split(".")[0] in self.context
        ):
            invalid_tf = s.invalidation.timeframe or self.base
            if invalid_tf in events:
                invalid_bar = events[invalid_tf][0]
                x = resolve(s.invalidation.reference, self.context)
                if (
                    s.invalidation.condition == "close_below" and invalid_bar.close < x
                ) or (
                    s.invalidation.condition == "close_above" and invalid_bar.close > x
                ):
                    self.reset()
        for previous in s.sequence[: self.index]:
            strict_ob = previous.event == "order_block" and previous.ob_mode in (
                "confirmed_impulse",
                "structure_leg",
            )
            strict_gap = (
                previous.event == "fvg" and previous.fvg_mode == "confirmed_gap"
            )
            if not (strict_ob or strict_gap):
                continue
            origin = self.context.get(previous.id)
            origin_tf = previous.timeframe or self.base
            if not origin:
                continue
            if origin_tf in events:
                close = events[origin_tf][0].close
                low, high = (
                    (origin["origin_ohlc"]["low"], origin["origin_ohlc"]["high"])
                    if strict_ob
                    else (origin["low"], origin["high"])
                )
                if (previous.direction == "bullish" and close < low) or (
                    previous.direction == "bearish" and close > high
                ):
                    self.reset()
                    break
            # If first-touch retest is requested after intervening stages, reject
            # a prior touch at the retest timeframe before it becomes eligible.
            if previous.ob_mode == "structure_leg" or strict_gap:
                for future in s.sequence[self.index + 1 :]:
                    ft = future.timeframe or self.base
                    if (
                        future.first_touch_only
                        and future.reference == f"${previous.id}.zone"
                        and ft in events
                        and now > origin["close_timestamp"]
                        and touched(future, events[ft][0], self.context)
                    ):
                        self.reset()
                        break
                if not self.index:
                    break
        if was_active and not self.index and not self.reseed:
            return None
        step = s.sequence[self.index]
        tf = step.timeframe or self.base
        if tf not in events:
            return None
        bar, fresh = events[tf]
        found = match(step, fresh, bar, self.context)
        if found is None:
            if step.first_touch_only and touched(step, bar, self.context):
                self.reset()
            return None
        if step.event == "order_block" and (
            step.min_displacement_ratio is not None
            or step.ob_mode in ("confirmed_impulse", "structure_leg")
        ):
            identity = (tf, step.direction, found["origin_timestamp"])
            if identity in self.seen_origins:
                return None
            self.seen_origins.add(identity)
        self.context[step.id] = dict(
            found, bar=i, timestamp=bar.timestamp, close_timestamp=now, timeframe=tf
        )
        self.index += 1
        self.last_close = now
        if self.index == len(s.sequence):
            result = self.context
            self.reset()
            return result
        return None


class MultiSequencePool:
    """Track independently seeded setups. First-touch/expiry rules stay unchanged.

    Each candidate consumes the first matching next stage. Oldest completed
    candidate wins if several finish in the same direction on the same close.
    No candidate is resurrected or carried beyond its own expiration.
    """

    def __init__(self, strategy):
        self.strategy = strategy
        self.active = []
        self.seen_origins = set()
        self.stats = defaultdict(int)

    def reset(self):
        self.stats["discarded_by_bias"] += len(self.active)
        self.active.clear()

    def advance(self, i, c, events):
        completed = []
        remaining = []
        for seq in self.active:
            previous = seq.index
            ctx = seq.advance(i, c, events)
            if ctx is not None:
                completed.append(ctx)
                self.stats["completed"] += 1
            elif seq.index > 0:
                remaining.append(seq)
                if seq.index > previous:
                    self.stats["stage_" + str(seq.index)] += 1
            else:
                self.stats["invalid_expired_or_failed_touch"] += 1
        # Independently consider a new seed even while older setups are active.
        seed = MultiSequence(self.strategy, reseed=False)
        seed.seen_origins = self.seen_origins
        ctx = seed.advance(i, c, events)
        if ctx is not None:
            completed.append(ctx)
            self.stats["completed"] += 1
            self.stats["stage_1"] += 1
        elif seed.index:
            remaining.append(seed)
            self.stats["stage_1"] += 1
        self.active = remaining
        self.stats["peak_active"] = max(self.stats["peak_active"], len(remaining))
        return completed
