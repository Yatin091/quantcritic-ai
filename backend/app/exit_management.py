"""Causal close-confirmed stop updates and partial execution ledger.
All stop changes become effective on the next bar. Stop-first on uncertain bars.
"""

import math
from .schemas import INTERVAL_MS


def initialize(p, risk, capital, fee, slip, step):
    p["initial_stop"] = p["stop"]
    p["active_stop"] = p["stop"]
    p["active_stop_reason"] = "initial_stop"
    p["remaining_quantity"] = p["quantity"]
    p["exit_fills"] = []
    p["stop_history"] = []
    p["initial_price_risk"] = abs(p["entry"] - p["stop"])
    p["account_equity_at_entry"] = capital
    p["planned_risk_percent"] = 100 * p["planned_risk"] / capital
    p["entry_notional"] = p["quantity"] * p["entry"]
    p["exposure_multiple"] = p["entry_notional"] / capital
    p["requested_risk_percent"] = risk.account_risk_percent
    p["risk_budget"] = (
        p["position_sizing"]["requested_risk"]
        if p.get("position_sizing")
        else risk.budget_for(capital, p["planned_risk"] / p["quantity"])
    )
    p["initial_stop_fill"] = p["stop"] * (
        1 - (1 if p["direction"] == "long" else -1) * slip
    )
    p["stop_history"].append(
        {
            "effective_timestamp": p["entry_timestamp"],
            "stop": p["stop"],
            "reason": "initial_stop",
        }
    )
    p["_partial_index"] = 0
    p["_trail_armed"] = False
    p["_favorable_extreme"] = p["entry"]


def close_quantity(p, qty, raw, c, i, side, fee, slip, reason, fill_price=None):
    """Allocate entry fee proportionally; realized balances book only this leg."""
    qty = min(qty, p["remaining_quantity"])
    exit_price = fill_price(raw, -side) if fill_price else raw * (1 - side * slip)
    gross = side * (exit_price - p["entry"]) * qty
    entry_fee = p["entry_fee"] * qty / p["quantity"]
    exit_fee = exit_price * qty * fee
    row = {
        "timestamp": c.timestamp,
        "bar": i,
        "reason": reason,
        "trigger_price": raw,
        "price": exit_price,
        "quantity": qty,
        "gross_pnl": gross,
        "entry_fee": entry_fee,
        "exit_fee": exit_fee,
        "fees": entry_fee + exit_fee,
        "net_pnl": gross - entry_fee - exit_fee,
        "active_stop": p["active_stop"],
    }
    p["exit_fills"].append(row)
    p["remaining_quantity"] -= qty
    return row


def bar_orders(p, c, side, mg):
    """Return stop (if hit) or reached targets in order. No guessed OHLC path."""
    stop = p["active_stop"]
    target = p["target"]
    entry = p["entry"]
    r = p["initial_price_risk"]
    remaining = mg.partial_targets[p["_partial_index"] :]
    targets = [
        (entry + side * r * x.at_r, x.quantity_percent, "partial_target")
        for x in remaining
    ] + ([(target, None, "target")] if target is not None else [])
    if side * (c.open - stop) <= 0:
        return [(c.open, None, "stop_gap")], False
    favorable = c.high if side == 1 else c.low
    unfavorable = c.low if side == 1 else c.high
    # A favorable opening gap is known to precede any intrabar stop. Book the
    # gapped targets first at their levels (conservative limit-fill assumption).
    gaps = [x for x in targets if side * (c.open - x[0]) >= 0]
    if gaps and gaps[-1][2] == "target":
        return gaps, False
    rest = targets[len(gaps) :]
    hits = [x for x in rest if side * (favorable - x[0]) >= 0]
    if side * (unfavorable - stop) <= 0:
        return gaps + [(stop, None, "stop_ambiguous" if hits else "stop")], bool(hits)
    return gaps + hits, False


def update_stop(p, c, i, side, mg, features, step):
    entry = p["entry"]
    r = p["initial_price_risk"]
    old = p["active_stop"]
    candidate = old
    reason = None
    evidence = {}
    extreme = c.high if side == 1 else c.low
    p["_favorable_extreme"] = (max if side == 1 else min)(
        p["_favorable_extreme"], extreme
    )

    def improve(level, why, ev):
        nonlocal candidate, reason, evidence
        if math.isfinite(level) and level > 0 and side * (level - candidate) > 0:
            candidate = level
            reason = why
            evidence = ev

    if mg.breakeven:
        be = mg.breakeven
        raw = extreme if be.trigger_mode == "touch" else c.close
        if side * (raw - entry) / r >= be.trigger_r:
            improve(
                entry,
                "breakeven",
                {"trigger_mode": be.trigger_mode, "trigger_price": raw},
            )
    for lock in mg.stop_locks:
        raw = extreme if lock.trigger_mode == "touch" else c.close
        if side * (raw - entry) / r >= lock.trigger_r:
            improve(
                entry + side * r * lock.lock_r,
                "profit_lock",
                {
                    "trigger_mode": lock.trigger_mode,
                    "trigger_price": raw,
                    "trigger_r": lock.trigger_r,
                    "lock_r": lock.lock_r,
                },
            )
    tr = mg.trailing_stop
    if tr:
        raw = extreme if tr.activation_mode == "touch" else c.close
        if p["_trail_armed"] or side * (raw - entry) / r >= tr.activation_r:
            p["_trail_armed"] = True
            basis = c.close if tr.basis == "close" else p["_favorable_extreme"]
            distance = (
                basis * tr.value / 100
                if tr.type == "percent"
                else tr.value
                if tr.type == "price_distance"
                else r * tr.value
                if tr.type == "risk_multiple"
                else float(features[tr.atr_id][i]) * tr.value
            )
            if math.isfinite(distance) and distance > 0:
                improve(
                    basis - side * distance,
                    "trailing_stop",
                    {
                        "trail_basis": tr.basis,
                        "basis_price": basis,
                        "distance": distance,
                        "activation_mode": tr.activation_mode,
                        "activation_r": tr.activation_r,
                    },
                )
    if reason:
        p["active_stop"] = candidate
        p["active_stop_reason"] = reason
        p["stop_history"].append(
            {
                "effective_timestamp": c.timestamp + step,
                "confirmed_bar_timestamp": c.timestamp,
                "stop": candidate,
                "previous_stop": old,
                "reason": reason,
                "confirmation_close": c.close,
                **evidence,
            }
        )


def public_trade(p, last, c, i):
    fills = p["exit_fills"]
    gross = sum(x["gross_pnl"] for x in fills)
    fees = sum(x["fees"] for x in fills)
    net = sum(x["net_pnl"] for x in fills)
    row = {k: v for k, v in p.items() if not k.startswith("_")}
    row.update(
        exit=last["price"],
        exit_timestamp=c.timestamp,
        exit_bar=i,
        exit_reason=last["reason"],
        gross_pnl=gross,
        fees=fees,
        net_pnl=net,
        r_multiple=net / p["planned_risk"],
        bars_held=i - p["entry_bar"] + 1,
        remaining_quantity=0.0,
        weighted_exit_price=sum(x["price"] * x["quantity"] for x in fills)
        / p["quantity"],
        partial_exit_count=sum(x["reason"] == "partial_target" for x in fills),
    )
    return row
