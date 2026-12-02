"""Single-position, next-open simulation with conservative ambiguous-bar handling."""

import math
from collections import defaultdict
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
import pandas as pd
from .schemas import (
    Strategy,
    Settings,
    ConditionGroup,
    Indicator,
    operand_parts,
    INTERVAL_MS,
)
from .market_data import validate
from .indicators import features
from .price_action import Structure, Sequence, resolve
from .multitimeframe import (
    Timeline,
    MultiSequence,
    MultiSequencePool,
    needs_timeline,
    parallel_tracking,
)
from . import exit_management as exits
from .research_cache import active_cache
from .position_sizing import size_position
from .entry_policy import EntryPolicy


def evaluate(group, f, i):
    def check(c):
        if isinstance(c, ConditionGroup):
            return evaluate(c, f, i)

        def val(x, j):
            if not isinstance(x, str):
                return x
            key, offset = operand_parts(x)
            j -= offset
            return float(f[key][j]) if j >= 0 else float("nan")

        a, b = val(c.left, i), val(c.right, i)
        if not all(map(math.isfinite, (a, b))):
            return None
        op = c.operator
        if op.startswith("crosses"):
            if i == 0:
                return None
            p, q = val(c.left, i - 1), val(c.right, i - 1)
            if not all(map(math.isfinite, (p, q))):
                return None
            return p <= q and a > b if op == "crosses_above" else p >= q and a < b
        return {
            "greater_than": a > b,
            "less_than": a < b,
            "equal_to": a == b,
            "greater_or_equal": a >= b,
            "less_or_equal": a <= b,
        }[op]

    if group is None:
        return True
    values = [check(c) for c in group.conditions]
    # Three-valued logic: NOT must never turn unavailable indicator data into a signal.
    if group.mode == "not":
        return None if values[0] is None else not values[0]
    if group.mode == "all":
        return False if False in values else None if None in values else True
    return True if True in values else None if None in values else False


def run(
    strategy: Strategy,
    candles,
    settings: Settings,
    trade_start=0,
    *,
    visual_features=False,
):
    if strategy.uses_legacy_schedule():
        from .scheduled import run_scheduled

        return run_scheduled(strategy, candles, settings, trade_start)
    validate(candles, strategy.market)
    cache = active_cache.get()
    df = None

    def frame():
        nonlocal df
        if df is None:
            df = pd.DataFrame([c.model_dump() for c in candles])
        return df

    timeline = Timeline(strategy, candles) if needs_timeline(strategy) else None

    def cached_features(s):
        compute = lambda: features(frame(), s)
        # Only run-local identical prefixes, no future data or reused external datasets.
        key = (
            len(candles),
            candles[0].timestamp,
            candles[-1].timestamp,
            tuple(x.model_dump_json() for x in s.indicators),
        )
        return cache.get(key, compute) if cache is not None else compute()

    f = timeline.features(frame()) if timeline else cached_features(strategy)
    regime_strategy = strategy.model_copy(
        update={"indicators": [Indicator(id="diagnostic_adx", type="ADX", period=14)]}
    )
    adx = cached_features(regime_strategy)["diagnostic_adx"]
    structure = (
        Structure(strategy.swing_length)
        if strategy.all_steps() and not timeline
        else None
    )
    factory = (
        MultiSequencePool
        if parallel_tracking(strategy)
        else MultiSequence
        if timeline
        else Sequence
    )
    pooled = factory is MultiSequencePool
    signal_stats = defaultdict(int)
    if strategy.setups:
        sequences = {
            side: factory(
                strategy.model_copy(
                    update={
                        "sequence": setup.sequence,
                        "invalidation": setup.invalidation,
                        "setups": None,
                        "direction": side,
                    }
                )
            )
            for side, setup in [
                ("long", strategy.setups.long),
                ("short", strategy.setups.short),
            ]
        }
    else:
        sequences = {"common": factory(strategy)}

    def reset_sequences():
        for seq in sequences.values():
            seq.reset()

    risk = strategy.risk
    point = risk.point_size
    if risk.point_size_source == "exchange_tick_size":
        from .scheduled import instrument

        symbol = strategy.market.symbol
        if cache is not None:
            if symbol not in cache.instrument_metadata:
                cache.instrument_metadata[symbol] = instrument(symbol)
            meta = cache.instrument_metadata[symbol]
        else:
            meta = instrument(symbol)
        point = float(meta["point_size"])

    def distance_value(rule):
        return rule.value * (
            point
            if rule.type == "fixed_points"
            else risk.pip_size
            if rule.type == "fixed_pips"
            else 1
        )

    balance = settings.initial_capital
    fee = settings.fee_bps / 10000
    slip = settings.slippage_bps / 10000
    mg = strategy.risk.exit_management
    step = INTERVAL_MS[strategy.market.timeframe]
    policy = EntryPolicy(strategy)
    calendar_stats = {}
    if policy.days is not None:
        calendar_stats["weekday_excluded"] = 0
    if policy.window:
        calendar_stats["session_excluded"] = 0
    if policy.cap is not None:
        calendar_stats["daily_limit"] = 0
    schedule = strategy.schedule
    offset = (
        sum(
            int(v) * k
            for v, k in zip(schedule.candle_open_time.split(":"), (3600000, 60000))
        )
        if schedule
        else None
    )
    side = 1 if strategy.direction == "long" else -1
    position = None
    pending = None
    pending_exit = None
    trades = []
    equity = []
    rejected = 0
    ambiguous = 0
    conflicts = 0
    fixed_unaffordable = 0

    def close_trade(raw, c, i, reason):
        nonlocal balance, position
        p = position
        if mg:
            last = exits.close_quantity(
                p, p["remaining_quantity"], raw, c, i, side, fee, slip, reason
            )
            balance += last["net_pnl"]
            trades.append(exits.public_trade(p, last, c, i))
            position = None
            return
        exit_price = raw * (1 - side * slip)
        gross = side * (exit_price - p["entry"]) * p["quantity"]
        exit_fee = exit_price * p["quantity"] * fee
        net = gross - p["entry_fee"] - exit_fee
        balance += net
        trades.append(
            {
                **p,
                "exit": exit_price,
                "exit_timestamp": c.timestamp,
                "exit_bar": i,
                "exit_reason": reason,
                "gross_pnl": gross,
                "fees": p["entry_fee"] + exit_fee,
                "net_pnl": net,
                "r_multiple": net / p["planned_risk"],
                "bars_held": i - p["entry_bar"] + 1,
            }
        )
        position = None

    for i, c in enumerate(candles):
        events = (
            timeline.update(i, c)
            if timeline
            else structure.update(c)
            if structure
            else []
        )
        if i < trade_start:
            continue
        # A close-confirmed market exit executes at the next open. Protective
        # opening gaps take precedence; no later high/low is used for this exit.
        if position and pending_exit is not None:
            p = position
            stop = p.get("active_stop", p["stop"])
            target = p["target"]
            if side * (c.open - stop) <= 0:
                close_trade(c.open, c, i, "stop_gap")
            else:
                if mg:
                    # Resting partials crossed by the opening gap fill at their
                    # original levels before the remaining market exit.
                    for partial in mg.partial_targets[p["_partial_index"] :]:
                        raw = p["entry"] + side * p["initial_price_risk"] * partial.at_r
                        if side * (c.open - raw) < 0:
                            break
                        leg = exits.close_quantity(
                            p,
                            p["quantity"] * partial.quantity_percent / 100,
                            raw,
                            c,
                            i,
                            side,
                            fee,
                            slip,
                            "partial_target",
                        )
                        balance += leg["net_pnl"]
                        p["_partial_index"] += 1
                if target is not None and side * (c.open - target) >= 0:
                    close_trade(target, c, i, "target")
                else:
                    close_trade(c.open, c, i, pending_exit)
            pending_exit = None
        if pending is not None:
            sig, ctx, side = pending
            pending = None
            entry = c.open * (1 + side * slip)
            sl = strategy.risk.stop_loss
            tp = strategy.risk.take_profit
            if sl.type == "percent":
                stop = entry * (1 - side * sl.value / 100)
            elif sl.type == "reference_level":
                ref = (
                    sl.short_reference
                    if side == -1 and sl.short_reference is not None
                    else sl.reference
                )
                stop = (
                    resolve(ref, ctx) * (1 - side * sl.buffer_percent / 100)
                    - side * sl.buffer_price_distance
                )
            elif sl.type == "signal_candle":
                stop = (candles[sig].low if side == 1 else candles[sig].high) * (
                    1 - side * sl.buffer_percent / 100
                ) - side * sl.buffer_price_distance
            elif sl.type in ("fixed_points", "fixed_pips", "price_distance"):
                stop = entry - side * distance_value(sl)
            else:
                atr_id = next(x.id for x in strategy.indicators if x.type == "ATR")
                stop = entry - side * sl.value * f[atr_id][sig]
            distance = side * (entry - stop)
            if tp.type == "none":
                target = None
            elif tp.type == "atr":
                target = (
                    entry
                    + side
                    * tp.value
                    * f[next(x.id for x in strategy.indicators if x.type == "ATR")][sig]
                )
            elif tp.type == "reference_level":
                target = resolve(tp.reference, ctx)
            else:
                target = entry + side * (
                    distance * tp.value
                    if tp.type == "risk_reward"
                    else entry * tp.value / 100
                    if tp.type == "percent"
                    else distance_value(tp)
                )
            if (
                not math.isfinite(distance)
                or (
                    target is not None
                    and (
                        not math.isfinite(target)
                        or side * (target - entry) <= 0
                        or target <= 0
                    )
                )
                or (
                    mg
                    and mg.partial_targets
                    and target is not None
                    and side * (target - entry)
                    <= distance * mg.partial_targets[-1].at_r
                )
                or distance <= 0
                or stop <= 0
                or balance <= 0
                or (side * (c.open - stop) <= 0)
            ):
                rejected += 1
            else:
                stop_fill = stop * (1 - side * slip)
                unit_risk = side * (entry - stop_fill) + fee * (entry + stop_fill)
                planned = risk.budget_for(
                    balance, unit_risk, initial_capital=settings.initial_capital
                )
                quantity, sizing = size_position(
                    balance,
                    planned,
                    unit_risk,
                    entry,
                    fee,
                    risk.max_notional_multiple,
                    fixed_quantity=risk.fixed_quantity,
                    initial_risk_base=settings.initial_capital
                    if risk.sizing_policy == "rpt_initial"
                    else None,
                )
                if quantity <= 0:
                    rejected += 1
                    fixed_unaffordable += int(
                        "fixed_quantity_unaffordable" in sizing["limits"]
                    )
                if quantity > 0:
                    policy.record(c.timestamp)
                    position = {
                        "signal_timestamp": candles[sig].timestamp,
                        "entry_timestamp": c.timestamp,
                        "entry_bar": i,
                        "entry": entry,
                        "stop": stop,
                        "target": target,
                        "quantity": quantity,
                        "direction": "long" if side == 1 else "short",
                        "entry_fee": entry * quantity * fee,
                        "planned_risk": quantity * unit_risk,
                        "events": ctx,
                        "market_regime": (
                            "unknown"
                            if not math.isfinite(adx[sig])
                            else "trending"
                            if adx[sig] >= 25
                            else "ranging"
                        ),
                    }
        if position and position["entry_bar"] == i:
            position.update(
                risk_budget=planned,
                entry_notional=entry * quantity,
                signal_ohlc=candles[sig].model_dump(mode="json"),
                position_sizing=sizing,
            )
        if position and position["entry_bar"] == i and mg:
            exits.initialize(position, strategy.risk, balance, fee, slip, step)
        if (
            position
            and position["entry_bar"] == i
            and (timeline or strategy.entries or mg)
        ):
            position["signal_close_timestamp"] = c.timestamp
            position["entry_evidence"] = {
                k: float(v[sig]) for k, v in f.items() if math.isfinite(v[sig])
            }
            if strategy.entries:
                group = strategy.entries.long if side == 1 else strategy.entries.short

                def record(g):
                    for rule in g.conditions:
                        if isinstance(rule, ConditionGroup):
                            record(rule)
                        else:
                            for operand in (rule.left, rule.right):
                                if isinstance(operand, str):
                                    key, offset = operand_parts(operand)
                                    j = sig - offset
                                    if j >= 0 and math.isfinite(f[key][j]):
                                        position["entry_evidence"][operand] = float(
                                            f[key][j]
                                        )

                record(group)
        if position and position["entry_bar"] == i and schedule:
            position["signal_close_timestamp"] = c.timestamp
            position.setdefault("entry_evidence", {}).update(
                signal_open=candles[sig].open, signal_close=candles[sig].close
            )
        if position and mg:
            orders, uncertain = exits.bar_orders(position, c, side, mg)
            ambiguous += int(uncertain)
            for raw, pct, reason in orders:
                if pct is None:
                    close_trade(raw, c, i, reason)
                    break
                leg = exits.close_quantity(
                    position,
                    position["quantity"] * pct / 100,
                    raw,
                    c,
                    i,
                    side,
                    fee,
                    slip,
                    reason,
                )
                balance += leg["net_pnl"]
                position["_partial_index"] += 1
            if position and i < len(candles) - 1:
                exits.update_stop(position, c, i, side, mg, f, step)
        elif position:
            p = position
            stop = p["stop"]
            target = p["target"]
            # Gap through stop uses opening price; favorable target gap conservatively fills at target.
            if side * (c.open - stop) <= 0:
                close_trade(c.open, c, i, "stop_gap")
            elif target is not None and side * (c.open - target) >= 0:
                close_trade(target, c, i, "target")
            else:
                hit_stop = c.low <= stop if side == 1 else c.high >= stop
                hit_target = target is not None and (
                    c.high >= target if side == 1 else c.low <= target
                )
                if hit_stop and hit_target:
                    ambiguous += 1
                if hit_stop:
                    close_trade(stop, c, i, "stop_ambiguous" if hit_target else "stop")
                elif hit_target:
                    close_trade(target, c, i, "target")
        if position and i < len(candles) - 1 and strategy.position_exit:
            pe = strategy.position_exit
            group = pe.long if side == 1 else pe.short
            if group is not None and evaluate(group, f, i) is True:
                pending_exit = "condition_exit"
            elif (
                pe.max_holding_bars is not None
                and i - position["entry_bar"] + 1 >= pe.max_holding_bars
            ):
                pending_exit = "time_exit"
            if pending_exit:
                position["exit_signal_timestamp"] = c.timestamp
                position["exit_signal_close_timestamp"] = c.timestamp + step
                position["exit_signal_evidence"] = {
                    k: float(v[i]) for k, v in f.items() if math.isfinite(v[i])
                }
        if position and i == len(candles) - 1:
            close_trade(c.close, c, i, "end_of_data")
        if not strategy.all_steps() and strategy.entries and not schedule:
            for name in ("long", "short"):
                value = evaluate(getattr(strategy.entries, name), f, i)
                if value is True:
                    signal_stats[name + "_entry_conditions_met"] += 1
                    if position:
                        signal_stats["position_open"] += 1
                elif value is None:
                    signal_stats[name + "_entry_conditions_unknown"] += 1
        if pooled:
            candidates = []
            bias = evaluate(strategy.bias, f, i)
            if bias is True:
                for name, seq in sequences.items():
                    contexts = seq.advance(i, c, events)
                    for ctx in contexts:
                        sides = (
                            (name,)
                            if name != "common"
                            else ("long", "short")
                            if strategy.entries
                            else (strategy.direction,)
                        )
                        for candidate_side in sides:
                            group = (
                                getattr(strategy.entries, candidate_side)
                                if strategy.entries
                                else strategy.entry
                            )
                            value = evaluate(group, f, i)
                            if value is True:
                                candidates.append(
                                    (ctx, 1 if candidate_side == "long" else -1)
                                )
                            else:
                                signal_stats[
                                    "entry_filter_unknown"
                                    if value is None
                                    else "entry_filter_failed"
                                ] += 1
            else:
                reset_sequences()
            if candidates:
                signal_stats["eligible_setup_signals"] += len(candidates)
                if position is not None:
                    signal_stats["position_open"] += len(candidates)
                elif i == len(candles) - 1 or balance <= 0:
                    signal_stats["not_executable"] += len(candidates)
                elif len({x[1] for x in candidates}) > 1:
                    conflicts += 1
                else:
                    reason = policy.reason(candles[i + 1].timestamp)
                    if reason:
                        calendar_stats[reason] = calendar_stats.get(reason, 0) + 1
                    else:
                        pending = (i, *candidates[0])
                        signal_stats["same_side_collision"] += len(candidates) - 1
        elif position is None and i < len(candles) - 1:
            if evaluate(strategy.bias, f, i) is True and balance > 0:
                if schedule:
                    if c.timestamp % 86400000 == offset and c.close != c.open:
                        pending = (i, {}, 1 if c.close > c.open else -1)
                elif strategy.setups:
                    candidates = []
                    for name, seq in sequences.items():
                        ctx = seq.advance(i, c, events)
                        if (
                            ctx is not None
                            and evaluate(
                                getattr(strategy.entries, name)
                                if strategy.entries
                                else None,
                                f,
                                i,
                            )
                            is True
                        ):
                            candidates.append((ctx, 1 if name == "long" else -1))
                    if len(candidates) > 1:
                        conflicts += 1
                    elif candidates:
                        pending = (i, *candidates[0])
                        reset_sequences()
                else:
                    ctx = sequences["common"].advance(i, c, events)
                    if ctx is not None:
                        if strategy.entries:
                            long_value = evaluate(strategy.entries.long, f, i)
                            short_value = evaluate(strategy.entries.short, f, i)
                            signal_stats["indicator_unknown_bars"] += int(
                                long_value is None or short_value is None
                            )
                            go_long = long_value is True
                            go_short = short_value is True
                            if go_long and go_short:
                                conflicts += 1
                            elif go_long or go_short:
                                pending = (i, ctx, 1 if go_long else -1)
                        elif evaluate(strategy.entry, f, i) is True:
                            pending = (
                                i,
                                ctx,
                                1 if strategy.direction == "long" else -1,
                            )
            else:
                reset_sequences()
            if pending is not None:
                reason = policy.reason(candles[i + 1].timestamp)
                if reason:
                    calendar_stats[reason] = calendar_stats.get(reason, 0) + 1
                    pending = None
        else:
            reset_sequences()
        mtm = balance
        if position:
            p = position
            exit_mark = c.close * (1 - side * slip)
            if mg:
                qty = p["remaining_quantity"]
                mtm += (
                    side * (exit_mark - p["entry"]) * qty
                    - p["entry_fee"] * qty / p["quantity"]
                    - exit_mark * qty * fee
                )
            else:
                mtm += (
                    side * (exit_mark - p["entry"]) * p["quantity"]
                    - p["entry_fee"]
                    - exit_mark * p["quantity"] * fee
                )
        equity.append({"timestamp": c.timestamp, "equity": float(mtm)})
    return {
        **({"schedule_stats": calendar_stats} if calendar_stats else {}),
        **({"_visual_features": f} if visual_features else {}),
        "signal_diagnostics": {
            "counts": dict(signal_stats),
            "indicator_coverage": {
                key: {
                    "available_bars": int(
                        pd.Series(f[key][trade_start:]).notna().sum()
                    ),
                    "total_bars": len(candles) - trade_start,
                    "leading_unavailable_bars": next(
                        (
                            j
                            for j, v in enumerate(f[key][trade_start:])
                            if math.isfinite(v)
                        ),
                        len(candles) - trade_start,
                    ),
                }
                for ind in strategy.indicators
                for key in [ind.id]
            },
            "sequences": {
                name: dict(seq.stats) for name, seq in sequences.items() if pooled
            },
            "executed_trades": len(trades),
            "rejected_entries": rejected,
            "calendar": calendar_stats,
        },
        "trades": trades,
        "equity": equity,
        "rejected_entries": rejected,
        "fixed_quantity_unaffordable_entries": fixed_unaffordable,
        "ambiguous_bars": ambiguous,
        "conflicting_signals": conflicts,
        "initial_capital": settings.initial_capital,
        "final_capital": balance,
        **(
            {
                "distance_point_size": point,
                "execution_warning": "Point size is resolved; unscheduled simulation uses fractional quantity and unrounded fills.",
            }
            if risk.point_size_source
            else {}
        ),
        **(
            {
                "execution_warning": "Theoretical RPT: fractional quantity, no exposure cap, margin, liquidation or funding model."
            }
            if risk.sizing_policy in ("rpt_research", "rpt_initial")
            else {}
        ),
    }
