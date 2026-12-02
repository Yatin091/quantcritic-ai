"""Visual evidence from the simulator's actual feature arrays and matched events.
No indicator recomputation from truncated trade windows; no AI-generated geometry.
"""

import math
from bisect import bisect_left
from .schemas import ConditionGroup, INTERVAL_MS, operand_parts


def build_annotations(strategy, candles, trades, evidence, features):
    stamps = [c.timestamp for c in candles]
    indices = {t: i for i, t in enumerate(stamps)}
    step = INTERVAL_MS[strategy.market.timeframe]
    # Shared columns aligned to the deduplicated native OHLC rows.
    columns = []
    for ind in strategy.indicators:
        if ind.type not in ("EMA", "SMA") or ind.id not in features:
            continue
        arr = features[ind.id]
        columns.append(
            {
                "id": ind.id,
                "label": f"{ind.type} {ind.period} ({ind.timeframe or strategy.market.timeframe})",
                "timeframe": ind.timeframe or strategy.market.timeframe,
                "values": [
                    float(arr[indices[r[0]]])
                    if math.isfinite(arr[indices[r[0]]])
                    else None
                    for r in evidence["rows"]
                ],
            }
        )

    def atoms(group):
        if group is None:
            return
        for rule in group.conditions:
            if isinstance(rule, ConditionGroup):
                yield from atoms(rule)
            else:
                yield rule

    def value(operand, i):
        if not isinstance(operand, str):
            return operand
        key, lag = operand_parts(operand)
        j = i - lag
        if j < 0 or key not in features:
            return None
        v = float(features[key][j])
        return v if math.isfinite(v) else None

    annotations = []
    for t in trades:
        marks = []
        sig = t["signal_timestamp"]
        i = indices[sig]
        bar = candles[i]
        if strategy.schedule:
            marks.append(
                {
                    "kind": "marker",
                    "timestamp": sig,
                    "price": bar.close,
                    "label": f"{strategy.schedule.candle_open_time} UTC {t['direction'].upper()} signal",
                    "detail": f"Open {bar.open}; close {bar.close}. Entry at next open.",
                }
            )
        else:
            group = (
                getattr(strategy.entries, t["direction"])
                if strategy.entries
                else strategy.entry
            )
            # In OR / NOT groups only mark observed true crossings, never claim every rule was required.
            for rule in list(atoms(strategy.bias)) + list(atoms(group)):
                if not rule.operator.startswith("crosses") or i == 0:
                    continue
                a, b, p, q = (
                    value(rule.left, i),
                    value(rule.right, i),
                    value(rule.left, i - 1),
                    value(rule.right, i - 1),
                )
                if None in (a, b, p, q):
                    continue
                if not (
                    p <= q and a > b
                    if rule.operator == "crosses_above"
                    else p >= q and a < b
                ):
                    continue
                marks.append(
                    {
                        "kind": "marker",
                        "timestamp": sig,
                        "price": bar.close,
                        "label": f"{rule.left} {rule.operator.replace('_', ' ')} {rule.right}",
                        "detail": f"Previous: {p:.8g} / {q:.8g}; confirmed: {a:.8g} / {b:.8g}.",
                    }
                )
            seq = (
                getattr(strategy.setups, t["direction"]).sequence
                if strategy.setups
                else strategy.sequence
            )
            for rule in seq:
                event = t.get("events", {}).get(rule.id)
                if not event:
                    continue
                stamp = event["timestamp"]
                confirmed = event.get("close_timestamp", stamp + step) - step
                label = f"{rule.event.replace('_', ' ').upper()} · {rule.direction}"
                zone = event.get("zone")
                if zone and "bottom" in zone and "top" in zone:
                    origin = event.get("origin_timestamp", stamp)
                    if rule.event == "fvg":
                        origin = (
                            stamp
                            - 2
                            * INTERVAL_MS[rule.timeframe or strategy.market.timeframe]
                        )
                    marks.append(
                        {
                            "kind": "zone",
                            "timestamp": confirmed,
                            "start": origin,
                            "end": sig + step,
                            "low": zone["bottom"],
                            "high": zone["top"],
                            "price": (zone["bottom"] + zone["top"]) / 2,
                            "label": label,
                            "detail": f"Recorded zone {zone['bottom']} – {zone['top']}; confirmed {rule.timeframe or strategy.market.timeframe} candle.",
                        }
                    )
                    if rule.event == "order_block" and event.get("origin_ohlc"):
                        marks.append(
                            {
                                "kind": "marker",
                                "timestamp": origin,
                                "price": (zone["bottom"] + zone["top"]) / 2,
                                "label": "OB origin candle",
                                "detail": f"Recorded {rule.ob_zone} range from {event.get('origin_ohlc')}; available only after structure break closes at {event.get('close_timestamp', stamp + step)}.",
                            }
                        )
                        if event.get("impulse_timestamp") is not None:
                            marks.append(
                                {
                                    "kind": "marker",
                                    "timestamp": event["impulse_timestamp"],
                                    "price": event["impulse_close"],
                                    "label": "OB impulse candle",
                                    "detail": f"Structure-leg impulse ratio {event.get('displacement_ratio'):.3g}×; origin available only at break close.",
                                }
                            )
                        if event.get("break_level") is not None:
                            marks.append(
                                {
                                    "kind": "level",
                                    "timestamp": confirmed,
                                    "start": confirmed,
                                    "end": sig + step,
                                    "price": event["break_level"],
                                    "label": "OB structure break",
                                    "detail": f"Confirmed break; displacement ratio {event.get('displacement_ratio')}.",
                                }
                            )
                elif "level" in event:
                    marks.append(
                        {
                            "kind": "level",
                            "timestamp": confirmed,
                            "start": event.get(
                                "pivot_confirmed_timestamp", stamp - step
                            )
                            + INTERVAL_MS[rule.timeframe or strategy.market.timeframe]
                            if rule.event == "liquidity_sweep"
                            and "pivot_confirmed_timestamp" in event
                            else stamp,
                            "end": sig + step,
                            "price": event["level"],
                            "label": label,
                            "detail": f"Recorded structure level {event['level']}.",
                        }
                    )
                    if rule.event == "liquidity_sweep":
                        marks.append(
                            {
                                "kind": "marker",
                                "timestamp": confirmed,
                                "price": event["low"]
                                if rule.direction == "bullish"
                                else event["high"],
                                "label": "Sweep wick",
                                "detail": f"Confirmed reclaim of pivot {event['level']}; fresh pool: {event.get('fresh_pool', 'legacy')}.",
                            }
                        )
                elif "low" in event and "high" in event:
                    marks.append(
                        {
                            "kind": "marker",
                            "timestamp": confirmed,
                            "price": event["low"]
                            if rule.direction == "bullish"
                            else event["high"],
                            "label": label,
                            "detail": f"Recorded event candle range {event['low']} – {event['high']}.",
                        }
                    )
        if strategy.risk.stop_loss.type == "signal_candle":
            marks.append(
                {
                    "kind": "marker",
                    "timestamp": sig,
                    "price": bar.low if t["direction"] == "long" else bar.high,
                    "label": "Signal candle stop reference",
                    "detail": f"Actual candle extreme; initial SL {t['stop']}.",
                }
            )
        for change in t.get("stop_history", []):
            if change["reason"] == "breakeven":
                marks.append(
                    {
                        "kind": "marker",
                        "timestamp": change["effective_timestamp"],
                        "price": change["stop"],
                        "label": "BE active",
                        "detail": f"Stop moved to entry; effective next bar. Trigger {change.get('trigger_price', change.get('confirmation_close'))}.",
                    }
                )
            elif change["reason"] == "profit_lock":
                marks.append(
                    {
                        "kind": "marker",
                        "timestamp": change["effective_timestamp"],
                        "price": change["stop"],
                        "label": f"+{change['lock_r']:g}R locked",
                        "detail": f"Trigger {change['trigger_r']:g}R ({change['trigger_mode']}); confirmed at {change['trigger_price']}; active next bar, before costs.",
                    }
                )
        annotations.append(marks)
    return {
        "indicators": columns,
        "annotations": annotations,
        "annotation_note": "EMA/SMA values from the original execution feature arrays, aligned at confirmed candle close. Event zones/levels from recorded matched setup; native timeframe only. Markers are evidence, not independent validation of the strategy.",
    }
