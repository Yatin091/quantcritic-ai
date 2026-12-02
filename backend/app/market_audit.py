"""Re-fetch original candles and audit saved entries/fixed exits against observed OHLC.
Uses production indicator definitions but an independent predicate/fill-check routine.
No source code changes, no candle persistence, no assertion of intrabar tick order.
"""

import argparse, json, math
from decimal import Decimal, ROUND_CEILING, ROUND_FLOOR
from pathlib import Path
import pandas as pd
from .schemas import BacktestRequest, ConditionGroup, operand_parts, INTERVAL_MS
from .market_data import fetch, validate
from .research_v4 import fingerprint
from .indicators import features
from .execution_audit import audit_ledger
from .independent_indicators import reference_features


def audit_market(req, result, candles):
    req = BacktestRequest.model_validate(req)
    s = req.strategy
    validate(candles, s.market)
    digest = fingerprint(candles)
    expected = result.get("dataset", {}).get("sha256")
    matches = expected == digest if expected else None
    checks = 0
    failed = 0
    issues = []
    groups = {}

    def check(name, ok, i=None):
        nonlocal checks, failed
        checks += 1
        failed += not ok
        g = groups.setdefault(name, {"passed": 0, "failed": 0})
        g["passed" if ok else "failed"] += 1
        if not ok and len(issues) < 100:
            issues.append({"check": name, "trade": i})

    def near(name, a, b, i):
        check(name, math.isclose(a, b, rel_tol=1e-8, abs_tol=1e-7), i)

    if expected:
        check("Dataset fingerprint", matches)
    if req.data.source in ("binance", "bybit", "binance_cache"):
        check(
            "Requested UTC coverage",
            candles[0].timestamp == req.data.start_ms
            and candles[-1].timestamp + INTERVAL_MS[s.market.timeframe]
            == req.data.end_ms,
        )
    independent = (
        not s.all_steps()
        and not s.invalidation
        and all(x.type in ("EMA", "SMA") for x in s.indicators)
    )
    technical = independent or (
        not s.all_steps()
        and not s.invalidation
        and not any(
            x.timeframe not in (None, s.market.timeframe)
            or x.type in ("STRUCTURE_BIAS", "RANGE_POSITION")
            for x in s.indicators
        )
    )
    fixed = (
        not s.schedule
        and not s.risk.exit_management
        and not s.position_exit
        and s.risk.take_profit.type != "none"
    )
    if technical:
        f = (
            reference_features(s, candles)
            if independent
            else features(pd.DataFrame([c.model_dump() for c in candles]), s)
        )

        def number(v, i):
            if not isinstance(v, str):
                return float(v)
            name, lag = operand_parts(v)
            return float(f[name][i - lag]) if i >= lag else math.nan

        def predicate(c, i):
            if c is None:
                return True
            if isinstance(c, ConditionGroup):
                values = [predicate(x, i) for x in c.conditions]
                if c.mode == "not":
                    return None if values[0] is None else not values[0]
                if c.mode == "all":
                    return (
                        False if False in values else None if None in values else True
                    )
                return True if True in values else None if None in values else False
            a, b = number(c.left, i), number(c.right, i)
            if not math.isfinite(a) or not math.isfinite(b):
                return None
            if c.operator.startswith("crosses"):
                p, q = number(c.left, i - 1), number(c.right, i - 1)
                if not math.isfinite(p) or not math.isfinite(q):
                    return None
                return (
                    (p <= q and a > b)
                    if c.operator == "crosses_above"
                    else (p >= q and a < b)
                )
            return {
                "greater_than": a > b,
                "less_than": a < b,
                "equal_to": a == b,
                "greater_or_equal": a >= b,
                "less_or_equal": a <= b,
            }[c.operator]

    index = {c.timestamp: i for i, c in enumerate(candles)}
    slip = req.settings.slippage_bps / 10000
    meta = result.get("instrument", {})
    tick = (
        Decimal(str(meta["point_size"]))
        if s.schedule and meta.get("source") == "binance_exchangeInfo"
        else None
    )

    def fill(raw, side):
        if tick is None:
            return raw * (1 + side * slip)
        d = Decimal(str(raw)) * (1 + side * Decimal(str(slip)))
        return float(
            (d / tick).to_integral_value(
                rounding=ROUND_CEILING if side == 1 else ROUND_FLOOR
            )
            * tick
        )

    # Compare recorded origin / break / sweep candles with independent OHLC slices.
    # This is a recorded-event check, not a completeness proof of the SMC detector.
    from .multitimeframe import aggregate

    series = {
        tf: {
            c.timestamp: c
            for c in aggregate(
                candles, INTERVAL_MS[s.market.timeframe], INTERVAL_MS[tf]
            )
        }
        for tf in {
            step.timeframe or s.market.timeframe
            for step in s.all_steps()
            if step.event
            in (
                "order_block",
                "liquidity_sweep",
                "fvg",
                "bos",
                "choch",
                "breakout",
                "zone_retest",
                "level_retest",
                "rejection",
            )
        }
    }
    for j, t in enumerate(result["trades"], 1):
        i = index.get(t["signal_timestamp"])
        e = index.get(t["entry_timestamp"])
        x = index.get(t["exit_timestamp"])
        side = 1 if t["direction"] == "long" else -1
        present = (
            i is not None and e is not None and x is not None and i + 1 == e and e <= x
        )
        check("Signal, entry and exit OHLC timestamps", present, j)
        if not present:
            continue
        if technical:
            allowed = predicate(s.bias, i) is True
            if s.entries:
                l = predicate(s.entries.long, i) is True
                sh = predicate(s.entries.short, i) is True
                allowed = allowed and (l and not sh if side == 1 else sh and not l)
            else:
                allowed = allowed and predicate(s.entry, i) is True
            check("Recorded entry satisfies DSL signal", allowed, j)
            for name, recorded in t.get("entry_evidence", {}).items():
                # Compare only known feature operands; other metadata is not an indicator.
                key, lag = operand_parts(name) if isinstance(name, str) else (name, 0)
                if key in f and i >= lag:
                    near(
                        "Recorded indicator or OHLC evidence",
                        float(recorded),
                        number(name, i),
                        j,
                    )
        if s.schedule:
            c = candles[i]
            h, m = map(int, s.schedule.candle_open_time.split(":"))
            check(
                "Scheduled candle direction and UTC time",
                c.timestamp % 86400000 == (h * 60 + m) * 60000
                and side * (c.close - c.open) > 0,
                j,
            )
        if s.effective_weekdays() is not None:
            from datetime import datetime, timezone
            from .schedule_days import DAYS

            check(
                "Allowed UTC entry weekday",
                DAYS[
                    datetime.fromtimestamp(
                        candles[e].timestamp / 1000, timezone.utc
                    ).weekday()
                ]
                in s.effective_weekdays(),
                j,
            )
        near(
            "Entry fill versus actual next open",
            t["entry"],
            fill(candles[e].open, side),
            j,
        )
        if t["exit_reason"] in ("time_exit", "condition_exit"):
            near(
                "Rule exit fill versus actual next open",
                t["exit"],
                fill(candles[x].open, -side),
                j,
            )
        pe = s.position_exit
        if pe and pe.max_holding_bars is not None:
            check(
                "Position does not exceed maximum holding bars",
                x - e <= pe.max_holding_bars,
                j,
            )
        if t["exit_reason"] == "condition_exit" and technical:
            group = getattr(pe, t["direction"]) if pe else None
            check(
                "Recorded condition exit satisfies DSL",
                group is not None and predicate(group, x - 1) is True,
                j,
            )
        steps = getattr(s.setups, t["direction"]).sequence if s.setups else s.sequence
        for rule in steps:
            ev = t.get("events", {}).get(rule.id, {})
            if (
                rule.event
                not in (
                    "order_block",
                    "liquidity_sweep",
                    "fvg",
                    "bos",
                    "choch",
                    "breakout",
                    "zone_retest",
                    "level_retest",
                    "rejection",
                )
                or not ev
            ):
                continue
            tf = rule.timeframe or s.market.timeframe
            bars = series[tf]
            bar = bars.get(ev.get("timestamp"))
            origin = bars.get(ev.get("origin_timestamp", ev.get("pivot_timestamp")))
            width = INTERVAL_MS[tf]
            direction = 1 if rule.direction == "bullish" else -1
            if (
                rule.event in ("bos", "choch", "breakout")
                and ev.get("pivot_timestamp") is not None
            ):
                check(
                    "Structure pivot precedes confirmed break",
                    origin is not None
                    and bar is not None
                    and ev.get("pivot_confirmed_timestamp", 0) < bar.timestamp,
                    j,
                )
                if origin is not None and bar is not None:
                    level = origin.high if direction == 1 else origin.low
                    near("Structure break pivot price", ev["level"], level, j)
                    neighbors = [
                        bars.get(origin.timestamp + k * width)
                        for k in range(-s.swing_length, s.swing_length + 1)
                        if k
                    ]
                    check(
                        "Structure pivot and close break",
                        all(
                            c is not None
                            and (c.high < level if direction == 1 else c.low > level)
                            for c in neighbors
                        )
                        and direction * (bar.close - level) > 0
                        and ev["pivot_confirmed_timestamp"]
                        == origin.timestamp + s.swing_length * width,
                        j,
                    )
                    previous = ev.get("previous_trend")
                    if rule.event != "breakout":
                        check(
                            "Structure label matches recorded prior trend",
                            (rule.event == "choch")
                            == (
                                previous == ("bearish" if direction == 1 else "bullish")
                            ),
                            j,
                        )
            if rule.event == "fvg":
                first = bars.get(ev["timestamp"] - 2 * width)
                middle = bars.get(ev["timestamp"] - width)
                check(
                    "FVG three source candles exist",
                    first is not None and middle is not None and bar is not None,
                    j,
                )
                if first is not None and middle is not None and bar is not None:
                    lo, hi = (
                        (first.high, bar.low)
                        if direction == 1
                        else (bar.high, first.low)
                    )
                    check("FVG outer wicks do not overlap", hi > lo, j)
                    near("FVG lower edge", ev["zone"]["bottom"], lo, j)
                    near("FVG upper edge", ev["zone"]["top"], hi, j)
                    if rule.fvg_mode == "confirmed_gap":
                        check(
                            "FVG confirmed directional middle and minimum size",
                            direction * (middle.close - middle.open) > 0
                            and 100 * (hi - lo) / lo >= rule.min_gap_percent
                            and ev.get("origin_timestamp") == first.timestamp
                            and ev.get("middle_timestamp") == middle.timestamp,
                            j,
                        )
                        near(
                            "FVG size percent",
                            ev["gap_percent"],
                            100 * (hi - lo) / lo,
                            j,
                        )
            if (
                rule.event in ("zone_retest", "level_retest", "rejection")
                and bar is not None
            ):
                near("Retest/rejection source candle low", ev["low"], bar.low, j)
                near("Retest/rejection source candle high", ev["high"], bar.high, j)
                if rule.reference:
                    key, field = rule.reference[1:].split(".", 1)
                    ref = t["events"][key][field]
                    if rule.event == "zone_retest":
                        lo, hi = ref["bottom"], ref["top"]
                    else:
                        lo, hi = (
                            ref * (1 - rule.tolerance_percent / 100),
                            ref * (1 + rule.tolerance_percent / 100),
                        )
                    check(
                        "Retest candle intersects referenced level",
                        bar.low <= hi and bar.high >= lo,
                        j,
                    )
                    if rule.confirmation == "directional_close":
                        check(
                            "Retest directional close",
                            direction * (bar.close - bar.open) > 0
                            and (
                                bar.close >= hi if direction == 1 else bar.close <= lo
                            ),
                            j,
                        )
                    if (
                        rule.confirmation == "wick_rejection"
                        and rule.close_outside_zone
                    ):
                        check(
                            "Retest close outside zone",
                            bar.close >= hi if direction == 1 else bar.close <= lo,
                            j,
                        )
                if rule.event == "rejection" or rule.confirmation == "wick_rejection":
                    span = bar.high - bar.low
                    lower = min(bar.open, bar.close) - bar.low
                    upper = bar.high - max(bar.open, bar.close)
                    wick, other = (lower, upper) if direction == 1 else (upper, lower)
                    check(
                        "Wick rejection geometry",
                        span > 0
                        and wick / span >= rule.wick_fraction
                        and (
                            not rule.require_directional_body
                            or direction * (bar.close - bar.open) > 0
                        )
                        and (
                            rule.max_opposite_wick_fraction is None
                            or other / span <= rule.max_opposite_wick_fraction
                        ),
                        j,
                    )
            if rule.event == "order_block" and ev.get("origin_ohlc"):
                check(
                    "OB origin precedes confirmed break",
                    origin is not None
                    and bar is not None
                    and origin.timestamp < bar.timestamp,
                    j,
                )
                if origin is None or bar is None:
                    continue
                for key in ("open", "high", "low", "close"):
                    near(
                        "OB origin OHLC",
                        ev["origin_ohlc"][key],
                        getattr(origin, key),
                        j,
                    )
                lo, hi = (
                    (origin.low, origin.high)
                    if rule.ob_zone == "wick"
                    else tuple(sorted((origin.open, origin.close)))
                )
                near("OB zone lower bound", ev["low"], lo, j)
                near("OB zone upper bound", ev["high"], hi, j)
                if rule.ob_mode == "confirmed_impulse":
                    direction = 1 if rule.direction == "bullish" else -1
                    check(
                        "OB opposing origin and directional break",
                        direction * (origin.close - origin.open) < 0
                        and direction * (bar.close - bar.open) > 0
                        and direction * (bar.close - ev["break_level"]) > 0,
                        j,
                    )
                    width = INTERVAL_MS[tf]
                    prior = [bars.get(bar.timestamp - k * width) for k in range(1, 15)]
                    leg = [
                        bars.get(ts)
                        for ts in range(
                            origin.timestamp + width, bar.timestamp + width, width
                        )
                    ]
                    check(
                        "OB is last opposing candle in directional impulse",
                        0 < bar.timestamp - origin.timestamp <= 10 * width
                        and all(
                            c is not None and direction * (c.close - c.open) > 0
                            for c in leg
                        ),
                        j,
                    )
                    if all(c is not None for c in prior):
                        avg = sum(abs(c.close - c.open) for c in prior) / 14
                        check(
                            "OB displacement ratio independently checked",
                            avg > 0
                            and direction * (bar.close - bar.open) / avg
                            >= (rule.min_displacement_ratio or 1.5) - 1e-9,
                            j,
                        )
                        if avg > 0:
                            near(
                                "Recorded OB displacement ratio",
                                ev["displacement_ratio"],
                                direction * (bar.close - bar.open) / avg,
                                j,
                            )

            if rule.event == "order_block" and rule.ob_mode == "structure_leg":
                impulse = bars.get(ev.get("impulse_timestamp"))
                pivot = bars.get(ev.get("break_pivot_timestamp"))
                check(
                    "OB structure-leg origin, impulse and break order",
                    origin is not None
                    and impulse is not None
                    and bar is not None
                    and pivot is not None
                    and origin.timestamp < impulse.timestamp <= bar.timestamp
                    and 0 < bar.timestamp - origin.timestamp <= 20 * width
                    and pivot.timestamp + s.swing_length * width < bar.timestamp,
                    j,
                )
                if (
                    origin is not None
                    and impulse is not None
                    and bar is not None
                    and pivot is not None
                ):
                    prior = [
                        bars.get(impulse.timestamp - k * width) for k in range(1, 15)
                    ]
                    leg = [
                        bars.get(ts)
                        for ts in range(
                            origin.timestamp + width, bar.timestamp + width, width
                        )
                    ]
                    opposite = [
                        bars.get(ts)
                        for ts in range(
                            origin.timestamp + width, impulse.timestamp, width
                        )
                    ]
                    edge = origin.high if direction == 1 else origin.low
                    far = origin.low if direction == 1 else origin.high
                    level = pivot.high if direction == 1 else pivot.low
                    near("OB structure pivot level", ev["break_level"], level, j)
                    near("OB impulse close", ev["impulse_close"], impulse.close, j)
                    neighbors = [
                        bars.get(pivot.timestamp + k * width)
                        for k in range(-s.swing_length, s.swing_length + 1)
                        if k
                    ]
                    check(
                        "OB break pivot geometry",
                        all(
                            c is not None
                            and (c.high < level if direction == 1 else c.low > level)
                            for c in neighbors
                        ),
                        j,
                    )
                    check(
                        "OB impulse departs opposing candle and break closes beyond pivot",
                        direction * (origin.close - origin.open) < 0
                        and direction * (impulse.close - impulse.open) > 0
                        and direction * (impulse.close - edge) > 0
                        and direction * (bar.close - edge) > 0
                        and direction * (bar.close - level) > 0,
                        j,
                    )
                    check(
                        "OB last opposing candle before impulse",
                        all(
                            c is not None and direction * (c.close - c.open) >= 0
                            for c in opposite
                        ),
                        j,
                    )
                    check(
                        "OB no invalidating close within leg",
                        all(
                            c is not None and direction * (c.close - far) >= 0
                            for c in leg
                        ),
                        j,
                    )
                    if all(c is not None for c in prior):
                        avg = sum(abs(c.close - c.open) for c in prior) / 14
                        check(
                            "OB impulse independently meets displacement threshold",
                            avg > 0
                            and direction * (impulse.close - impulse.open) / avg
                            >= (rule.min_displacement_ratio or 1.5) - 1e-9,
                            j,
                        )
                        if avg > 0:
                            near(
                                "OB recorded impulse ratio",
                                ev["displacement_ratio"],
                                direction * (impulse.close - impulse.open) / avg,
                                j,
                            )
                    else:
                        check("OB impulse has full prior baseline", False, j)
                    if rule.ob_require_fvg:
                        gap = bars.get(ev.get("gap_timestamp"))
                        mid = bars.get(gap.timestamp - width) if gap else None
                        first = bars.get(gap.timestamp - 2 * width) if gap else None
                        check(
                            "OB requested directional FVG within leg",
                            gap is not None
                            and mid is not None
                            and first is not None
                            and origin.timestamp <= first.timestamp
                            and impulse.timestamp <= mid.timestamp
                            and gap.timestamp <= bar.timestamp
                            and direction * (mid.close - mid.open) > 0
                            and (
                                gap.low > first.high
                                if direction == 1
                                else gap.high < first.low
                            ),
                            j,
                        )

            if (
                rule.event == "liquidity_sweep"
                and ev.get("pivot_timestamp") is not None
            ):
                check(
                    "Sweep pivot exists and is confirmed earlier",
                    origin is not None
                    and bar is not None
                    and ev["pivot_confirmed_timestamp"] < bar.timestamp,
                    j,
                )
                if origin is None or bar is None:
                    continue
                level = origin.low if rule.direction == "bullish" else origin.high
                near("Sweep pivot price", ev["level"], level, j)
                check(
                    "Sweep wick through and close reclaim",
                    bar.low < level < bar.close
                    if rule.direction == "bullish"
                    else bar.close < level < bar.high,
                    j,
                )
                width = INTERVAL_MS[tf]
                n = s.swing_length
                neighbors = [
                    bars.get(origin.timestamp + k * width)
                    for k in range(-n, n + 1)
                    if k
                ]
                check(
                    "Sweep pivot is strictly confirmed",
                    all(
                        c is not None
                        and (
                            c.low > level
                            if rule.direction == "bullish"
                            else c.high < level
                        )
                        for c in neighbors
                    )
                    and ev["pivot_confirmed_timestamp"] == origin.timestamp + n * width,
                    j,
                )
                if rule.sweep_mode == "fresh_pool":
                    earlier = [
                        bars.get(ts)
                        for ts in range(
                            ev["pivot_confirmed_timestamp"] + width,
                            bar.timestamp,
                            width,
                        )
                    ]
                    check(
                        "Sweep pool has no earlier penetration",
                        all(
                            c is not None
                            and (
                                c.low >= level
                                if rule.direction == "bullish"
                                else c.high <= level
                            )
                            for c in earlier
                        ),
                        j,
                    )

        if s.risk.stop_loss.type == "signal_candle":
            raw = candles[i].low if side == 1 else candles[i].high
            near(
                "Signal candle protective extreme against OHLC",
                t["stop"],
                raw * (1 - side * s.risk.stop_loss.buffer_percent / 100)
                - side * s.risk.stop_loss.buffer_price_distance,
                j,
            )
        if s.risk.exit_management and t.get("exit_fills"):
            mg = s.risk.exit_management
            history = t.get("stop_history", [])
            part = 0
            step = INTERVAL_MS[s.market.timeframe]
            for change in history:
                if change["reason"] == "initial_stop":
                    continue
                k = index.get(change.get("confirmed_bar_timestamp"))
                check(
                    "Stop change confirmation candle exists",
                    k is not None and e <= k < x,
                    j,
                )
                if k is None:
                    continue
                near(
                    "Recorded stop confirmation close",
                    change["confirmation_close"],
                    candles[k].close,
                    j,
                )
                if change["reason"] == "breakeven" and mg.breakeven:
                    mode = mg.breakeven.trigger_mode
                    raw = (
                        candles[k].close
                        if mode == "close"
                        else candles[k].high
                        if side == 1
                        else candles[k].low
                    )
                    check(
                        "Breakeven trigger reached",
                        side * (raw - t["entry"])
                        >= mg.breakeven.trigger_r * abs(t["entry"] - t["stop"]) - 1e-8,
                        j,
                    )
                    near("Breakeven level", change["stop"], t["entry"], j)
                    if "trigger_price" in change:
                        near(
                            "Breakeven trigger price evidence",
                            change["trigger_price"],
                            raw,
                            j,
                        )
                if change["reason"] == "profit_lock":
                    lock = next(
                        (
                            p
                            for p in mg.stop_locks
                            if p.trigger_r == change.get("trigger_r")
                            and p.lock_r == change.get("lock_r")
                            and p.trigger_mode == change.get("trigger_mode")
                        ),
                        None,
                    )
                    check("Recorded profit lock configured", lock is not None, j)
                    if lock:
                        raw = (
                            candles[k].close
                            if lock.trigger_mode == "close"
                            else candles[k].high
                            if side == 1
                            else candles[k].low
                        )
                        check(
                            "Profit lock trigger reached",
                            side * (raw - t["entry"])
                            >= lock.trigger_r * abs(t["entry"] - t["stop"]) - 1e-8,
                            j,
                        )
                        near(
                            "Profit lock level",
                            change["stop"],
                            t["entry"]
                            + side * lock.lock_r * abs(t["entry"] - t["stop"]),
                            j,
                        )
                        near(
                            "Profit lock trigger evidence",
                            change["trigger_price"],
                            raw,
                            j,
                        )
                if (
                    change["reason"] == "trailing_stop"
                    and "basis_price" in change
                    and mg.trailing_stop
                ):
                    tr = mg.trailing_stop
                    risk = abs(t["entry"] - t["stop"])
                    # Independently rebuild the reference using only bars up to the change.
                    basis = (
                        candles[k].close
                        if tr.basis == "close"
                        else (
                            max([t["entry"]] + [b.high for b in candles[e : k + 1]])
                            if side == 1
                            else min([t["entry"]] + [b.low for b in candles[e : k + 1]])
                        )
                    )
                    near("Trailing basis versus OHLC", change["basis_price"], basis, j)
                    observed = max(
                        side
                        * (
                            (
                                b.close
                                if tr.activation_mode == "close"
                                else b.high
                                if side == 1
                                else b.low
                            )
                            - t["entry"]
                        )
                        for b in candles[e : k + 1]
                    )
                    check(
                        "Trailing activation reached",
                        observed >= tr.activation_r * risk - 1e-8,
                        j,
                    )
                    if tr.type == "atr" and technical:
                        distance = number(tr.atr_id, k) * tr.value
                        near(
                            "ATR trailing distance versus rule",
                            change["distance"],
                            distance,
                            j,
                        )
                        near(
                            "ATR trailing level versus OHLC",
                            change["stop"],
                            basis - side * distance,
                            j,
                        )
                    if tr.type != "atr":
                        distance = {
                            "risk_multiple": risk * tr.value,
                            "price_distance": tr.value,
                            "percent": basis * tr.value / 100,
                        }[tr.type]
                        near(
                            "Trailing distance versus rule",
                            change["distance"],
                            distance,
                            j,
                        )
                        near(
                            "Trailing level versus OHLC",
                            change["stop"],
                            basis - side * distance,
                            j,
                        )
            # Validate recorded legs against source candles and effective stop timeline.
            # This does NOT reconstruct every possible intrabar path or missing partial fill.
            for leg in t["exit_fills"]:
                k = index.get(leg["timestamp"])
                check("Managed fill candle exists", k is not None and e <= k <= x, j)
                if k is None:
                    continue
                c = candles[k]
                raw = leg["trigger_price"]
                reason = leg["reason"]
                active = t["stop"]
                for change in history:
                    if change["effective_timestamp"] <= c.timestamp:
                        active = change["stop"]
                near("Managed fill active stop", leg["active_stop"], active, j)
                near("Managed fill slippage", leg["price"], fill(raw, -side), j)
                if reason == "partial_target":
                    check(
                        "Declared partial target exists",
                        part < len(mg.partial_targets),
                        j,
                    )
                    if part < len(mg.partial_targets):
                        spec = mg.partial_targets[part]
                        near(
                            "Partial target trigger level",
                            raw,
                            t["entry"] + side * abs(t["entry"] - t["stop"]) * spec.at_r,
                            j,
                        )
                        near(
                            "Partial quantity",
                            leg["quantity"],
                            t["quantity"] * spec.quantity_percent / 100,
                            j,
                        )
                    part += 1
                    check(
                        "Partial trigger reached by OHLC",
                        side * ((c.high if side == 1 else c.low) - raw) >= -1e-8,
                        j,
                    )
                elif reason in ("stop", "stop_ambiguous"):
                    near("Protective stop level", raw, active, j)
                    check(
                        "Stop trigger reached by OHLC",
                        side * ((c.low if side == 1 else c.high) - raw) <= 1e-8,
                        j,
                    )
                elif reason == "stop_gap":
                    near("Gap stop uses open", raw, c.open, j)
                    check("Gap through active stop", side * (c.open - active) <= 0, j)
                elif reason == "target":
                    near("Final target level", raw, t["target"], j)
                    check(
                        "Final target reached by OHLC",
                        side * ((c.high if side == 1 else c.low) - raw) >= -1e-8,
                        j,
                    )
                elif reason in ("condition_exit", "time_exit"):
                    near("Managed market exit uses open", raw, c.open, j)
                elif reason == "end_of_data":
                    near("End of data uses close", raw, c.close, j)
        if fixed:
            stop, target = t["stop"], t["target"]
            found = None
            for k in range(e, len(candles)):
                c = candles[k]
                a = side * (c.open - stop) <= 0
                b = side * (c.open - target) >= 0
                hs = c.low <= stop if side == 1 else c.high >= stop
                ht = c.high >= target if side == 1 else c.low <= target
                if a:
                    found = (k, c.open, "stop_gap")
                elif b:
                    found = (k, target, "target")
                elif hs:
                    found = (k, stop, "stop_ambiguous" if ht else "stop")
                elif ht:
                    found = (k, target, "target")
                elif k == len(candles) - 1:
                    found = (k, c.close, "end_of_data")
                if found:
                    break
            k, raw, reason = found
            check(
                "First modeled protective exit and reason",
                k == x and t["exit_reason"] == reason,
                j,
            )
            near("Exit fill versus actual OHLC", t["exit"], fill(raw, -side), j)
    ledger = audit_ledger(req, result)
    coverage = {
        "entry_signals": technical or bool(s.schedule),
        "entry_fill": True,
        "fixed_exit_ohlc": fixed,
        "independent_ema_sma_formulas": independent,
        "recorded_managed_fill_checks": bool(s.risk.exit_management),
        "all_executed_trades": len(result["trades"]),
    }
    return {
        "status": "FAIL"
        if failed or ledger["failed"]
        else "PASS"
        if matches is True and technical and fixed and result["trades"]
        else "PARTIAL",
        "dataset_sha256": digest,
        "dataset_match": matches,
        "checks": checks,
        "failed": failed,
        "groups": groups,
        "first_100_issues": issues,
        "coverage": coverage,
        "ledger": ledger,
        "scope": "Checks recorded signals (independent EMA/SMA recurrence and completed UTC alignment when supported; otherwise production formulas for supported single-timeframe indicators), next-open fills, first fixed protective exit, and recorded managed fill levels/timing against OHLC. Includes recorded OB origin/impulse/zone, FVG geometry, structure break, retest/rejection and sweep pivot/reclaim checks when metadata is present. Does not prove completeness of signals/managed exits, tick ordering, or full SMC sequence formation. Managed audits remain PARTIAL even if all covered checks pass. Older exports without fingerprint cannot prove identical datasets.",
    }


def main():
    from dotenv import load_dotenv

    load_dotenv()
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("request", type=Path)
    p.add_argument("result", type=Path)
    p.add_argument("--output", type=Path)
    a = p.parse_args()
    req = BacktestRequest.model_validate_json(a.request.read_text())
    r = audit_market(
        req, json.loads(a.result.read_text()), fetch(req.strategy.market, req.data)
    )
    raw = json.dumps(r, indent=2, allow_nan=False)
    print(raw)
    if a.output:
        a.output.write_text(raw + "\n")
    raise SystemExit(1 if r["status"] == "FAIL" else 0)


if __name__ == "__main__":
    main()
