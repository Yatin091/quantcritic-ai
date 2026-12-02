"""Scheduled candle-direction simulator. No live orders or candle persistence."""

from decimal import Decimal, ROUND_CEILING, ROUND_FLOOR
from datetime import datetime, timezone
import httpx
from .market_data import validate
from .schemas import INTERVAL_MS
from . import exit_management as exits
from .position_sizing import size_position

DAY = 86400000
D = lambda x: Decimal(str(x))


def instrument(symbol):
    response = httpx.get("https://fapi.binance.com/fapi/v1/exchangeInfo", timeout=20)
    response.raise_for_status()
    row = next((r for r in response.json()["symbols"] if r["symbol"] == symbol), None)
    if row is None:
        raise ValueError("symbol not found in Binance USD-M exchangeInfo")
    filters = {f["filterType"]: f for f in row["filters"]}
    tick = D(filters["PRICE_FILTER"]["tickSize"])
    lot = filters["LOT_SIZE"]
    market = filters.get("MARKET_LOT_SIZE", lot)
    steps = [D(x["stepSize"]) for x in (lot, market) if D(x["stepSize"]) > 0]
    if not steps or tick <= 0 or any(max(steps) % x for x in steps):
        raise ValueError("invalid or incompatible exchange increments")
    maxima = [D(x["maxQty"]) for x in (lot, market) if D(x["maxQty"]) > 0]
    if not maxima:
        raise ValueError("missing quantity maximum")
    return {
        "source": "binance_exchangeInfo",
        "symbol": symbol,
        "point_size": str(tick),
        "quantity_step": str(max(steps)),
        "min_quantity": str(max(D(x["minQty"]) for x in (lot, market))),
        "max_quantity": str(min(maxima)),
        "min_notional": str(D(filters.get("MIN_NOTIONAL", {}).get("notional", 0))),
        "retrieved_at_utc": datetime.now(timezone.utc).isoformat(),
        "warning": "Current exchange specifications applied historically; historical tick/lot changes and funding not modeled.",
    }


def run_scheduled(strategy, candles, settings, trade_start=0):
    validate(candles, strategy.market)
    risk = strategy.risk
    schedule = strategy.schedule
    mg = risk.exit_management
    pe = strategy.position_exit
    from .research_cache import active_cache

    cache = active_cache.get()
    symbol = strategy.market.symbol
    if risk.point_size_source == "exchange_tick_size":
        if cache is None:
            meta = instrument(symbol)
        else:
            if symbol not in cache.instrument_metadata:
                cache.instrument_metadata[symbol] = instrument(symbol)
            meta = cache.instrument_metadata[symbol]
    else:
        meta = {
            "source": "manual",
            "point_size": str(risk.point_size or 1),
            "warning": "User-specified point size; exchange quantity filters not applied.",
        }
    point = D(meta["point_size"])
    tick = point if meta["source"] == "binance_exchangeInfo" else None

    def distance(rule):
        return D(rule.value) * (
            point
            if rule.type == "fixed_points"
            else D(risk.pip_size)
            if rule.type == "fixed_pips"
            else 1
        )

    sl_dist = distance(risk.stop_loss)
    tp_dist = (
        sl_dist * D(risk.take_profit.value)
        if risk.take_profit.type == "risk_reward"
        else distance(risk.take_profit)
    )
    if (
        mg
        and mg.partial_targets
        and D(mg.partial_targets[-1].at_r) * sl_dist >= tp_dist
    ):
        raise ValueError("Partial targets must be below final target")
    if tick and (tp_dist % tick or sl_dist % tick):
        raise ValueError("protective distance does not align with exchange tick")
    fee = D(settings.fee_bps) / 10000
    slip = D(settings.slippage_bps) / 10000
    balance = D(settings.initial_capital)
    position = None
    pending = None
    trades = []
    equity = []
    ambiguous = rejected = 0
    last_day = None
    fixed_unaffordable = 0
    skipped = {"doji": 0, "position_open": 0, "daily_limit": 0, "no_next_candle": 0}
    from .entry_policy import EntryPolicy

    policy = EntryPolicy(strategy)
    allowed = policy.days
    if allowed is not None:
        skipped["weekday_excluded"] = 0
    if policy.window:
        skipped["session_excluded"] = 0
    h, m = map(int, schedule.candle_open_time.split(":"))
    offset = (h * 60 + m) * 60000
    step = INTERVAL_MS[strategy.market.timeframe]

    def fill(raw, side):
        p = D(raw) * (1 + side * slip)
        if tick:
            p = (p / tick).to_integral_value(
                rounding=ROUND_CEILING if side == 1 else ROUND_FLOOR
            ) * tick
        return p

    def managed_leg(raw, c, i, reason, qty):
        nonlocal balance
        p = position
        leg = exits.close_quantity(
            p,
            qty,
            float(raw),
            c,
            i,
            p["side"],
            float(fee),
            float(slip),
            reason,
            fill_price=lambda raw, side: float(fill(raw, side)),
        )
        balance += D(leg["net_pnl"])
        return leg

    def close(raw, c, i, reason):
        nonlocal balance, position
        p = position
        side = p["side"]
        if mg:
            last = managed_leg(raw, c, i, reason, p["remaining_quantity"])
            row = exits.public_trade(p, last, c, i)
            row.pop("side", None)
            trades.append(row)
            position = None
            return
        exit_price = fill(raw, -side)
        gross = side * (exit_price - p["entry"]) * p["quantity"]
        exit_fee = exit_price * p["quantity"] * fee
        net = gross - p["entry_fee"] - exit_fee
        balance += net
        row = {
            k: float(v) if isinstance(v, Decimal) else v
            for k, v in p.items()
            if k != "side"
        }
        row.update(
            exit=float(exit_price),
            exit_timestamp=c.timestamp,
            exit_bar=i,
            exit_reason=reason,
            gross_pnl=float(gross),
            fees=float(p["entry_fee"] + exit_fee),
            net_pnl=float(net),
            r_multiple=float(net / p["planned_risk"]),
            bars_held=i - p["entry_bar"] + 1,
        )
        trades.append(row)
        position = None

    for i in range(trade_start, len(candles)):
        c = candles[i]
        day = c.timestamp // DAY
        if pending:
            sig, side = pending
            pending = None
            if c.timestamp != sig.timestamp + step:
                raise ValueError("missing immediate next candle")
            if position is not None or last_day == day:
                skipped["daily_limit"] += 1
            else:
                entry = fill(c.open, side)
                stop = entry - side * sl_dist
                target = entry + side * tp_dist
                if min(entry, stop, target, balance) <= 0:
                    rejected += 1
                else:
                    stop_fill = fill(stop, -side)
                    unit = side * (entry - stop_fill) + fee * (entry + stop_fill)
                    budget = (
                        D(risk.fixed_quantity) * unit
                        if risk.fixed_quantity is not None
                        else min(balance, D(risk.account_risk_usdt))
                        if risk.account_risk_usdt is not None
                        else (
                            D(settings.initial_capital)
                            if risk.sizing_policy == "rpt_initial"
                            else balance
                        )
                        * D(risk.account_risk_percent)
                        / 100
                    )
                    qty, sizing = size_position(
                        balance,
                        budget,
                        unit,
                        entry,
                        fee,
                        D(risk.max_notional_multiple)
                        if risk.max_notional_multiple is not None
                        else None,
                        meta if tick else None,
                        fixed_quantity=risk.fixed_quantity,
                        initial_risk_base=D(settings.initial_capital)
                        if risk.sizing_policy == "rpt_initial"
                        else None,
                    )
                    if qty <= 0:
                        rejected += 1
                        fixed_unaffordable += int(
                            "fixed_quantity_unaffordable" in sizing["limits"]
                        )
                    else:
                        last_day = day
                        policy.record(c.timestamp)
                        position = {
                            "side": side,
                            "direction": "long" if side == 1 else "short",
                            "signal_timestamp": sig.timestamp,
                            "signal_close_timestamp": sig.timestamp + step,
                            "entry_timestamp": c.timestamp,
                            "entry_bar": i,
                            "entry": entry,
                            "stop": stop,
                            "target": target,
                            "quantity": qty,
                            "entry_fee": entry * qty * fee,
                            "planned_risk": qty * unit,
                            "events": {},
                            "market_regime": "unknown",
                            "entry_evidence": {
                                "signal_open": sig.open,
                                "signal_close": sig.close,
                                "point_size": float(point),
                                "stop_distance": float(sl_dist),
                                "target_distance": float(tp_dist),
                            },
                            "signal_ohlc": sig.model_dump(mode="json"),
                            "position_sizing": sizing,
                        }
                        if mg:
                            position = {
                                k: float(v) if isinstance(v, Decimal) else v
                                for k, v in position.items()
                            }
                            exits.initialize(
                                position,
                                risk,
                                float(balance),
                                float(fee),
                                float(slip),
                                step,
                            )
                            position["initial_stop_fill"] = float(fill(stop, -side))
        # Time exits are next-open orders; protective opening gaps take precedence.
        if position and pe and i - position["entry_bar"] >= pe.max_holding_bars:
            p = position
            side = p["side"]
            op = D(c.open)
            stop = D(p.get("active_stop", p["stop"]))
            target = D(p["target"])
            if side * (op - stop) <= 0:
                close(op, c, i, "stop_gap")
            else:
                if mg:
                    for partial in mg.partial_targets[p["_partial_index"] :]:
                        raw = p["entry"] + side * p["initial_price_risk"] * partial.at_r
                        if side * (c.open - raw) < 0:
                            break
                        managed_leg(
                            raw,
                            c,
                            i,
                            "partial_target",
                            p["quantity"] * partial.quantity_percent / 100,
                        )
                        p["_partial_index"] += 1
                if side * (op - target) >= 0:
                    close(target, c, i, "target")
                else:
                    p["exit_signal_timestamp"] = c.timestamp - step
                    p["exit_signal_close_timestamp"] = c.timestamp
                    close(op, c, i, "time_exit")
        if position and mg:
            p = position
            side = p["side"]
            orders, uncertain = exits.bar_orders(p, c, side, mg)
            ambiguous += int(uncertain)
            for raw, pct, reason in orders:
                if pct is None:
                    close(raw, c, i, reason)
                    break
                managed_leg(raw, c, i, reason, p["quantity"] * pct / 100)
                p["_partial_index"] += 1
            if position and i < len(candles) - 1:
                exits.update_stop(position, c, i, side, mg, {}, step)
        elif position:
            p = position
            side = p["side"]
            stop = p["stop"]
            target = p["target"]
            op = D(c.open)
            if side * (op - stop) <= 0:
                close(op, c, i, "stop_gap")
            elif side * (op - target) >= 0:
                close(target, c, i, "target")
            else:
                hit_stop = D(c.low) <= stop if side == 1 else D(c.high) >= stop
                hit_target = D(c.high) >= target if side == 1 else D(c.low) <= target
                if hit_stop and hit_target:
                    ambiguous += 1
                if hit_stop:
                    close(stop, c, i, "stop_ambiguous" if hit_target else "stop")
                elif hit_target:
                    close(target, c, i, "target")
        if i == len(candles) - 1 and position:
            close(c.close, c, i, "end_of_data")
        if c.timestamp % DAY == offset:
            if (reason := policy.reason(c.timestamp + step)) is not None:
                skipped[reason] = skipped.get(reason, 0) + 1
            elif c.close == c.open:
                skipped["doji"] += 1
            elif i == len(candles) - 1:
                skipped["no_next_candle"] += 1
            elif position is not None:
                skipped["position_open"] += 1
            elif last_day == (c.timestamp + step) // DAY:
                skipped["daily_limit"] += 1
            else:
                pending = (c, 1 if c.close > c.open else -1)
        mtm = balance
        if position:
            p = position
            mark = fill(c.close, -p["side"])
            qty = D(p["remaining_quantity"] if mg else p["quantity"])
            mtm += (
                p["side"] * (mark - D(p["entry"])) * qty
                - D(p["entry_fee"]) * qty / D(p["quantity"])
                - mark * qty * fee
            )
        equity.append({"timestamp": c.timestamp, "equity": float(mtm)})
    return {
        "trades": trades,
        "equity": equity,
        "rejected_entries": rejected,
        "fixed_quantity_unaffordable_entries": fixed_unaffordable,
        "ambiguous_bars": ambiguous,
        "initial_capital": settings.initial_capital,
        "final_capital": float(balance),
        "instrument": meta,
        "schedule_stats": skipped,
        "execution_warning": "Single position; daily cap counts actual UTC entry date; open positions closed at dataset end; no funding. Point distances are relative to simulated fill; fees/slippage affect realized R. Managed stop changes are effective next bar; breakeven excludes costs."
        + (
            " Theoretical RPT: fractional quantity, no exposure cap, margin, liquidation or funding model."
            if risk.sizing_policy in ("rpt_research", "rpt_initial")
            else ""
        ),
    }
