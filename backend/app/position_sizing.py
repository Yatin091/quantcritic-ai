"""Risk-based sizing with explicit capital and exchange constraints."""

from decimal import Decimal, ROUND_FLOOR


def size_position(
    balance,
    budget,
    unit_risk,
    entry,
    fee,
    cap,
    instrument=None,
    *,
    fixed_quantity=None,
    initial_risk_base=None,
):
    risk_base = balance if initial_risk_base is None else initial_risk_base
    requested = (
        type(budget)(str(fixed_quantity))
        if fixed_quantity is not None
        else budget / unit_risk
    )
    research = cap is None
    affordable = None if research else balance * cap / (entry * (1 + fee))
    qty = requested if research else min(requested, affordable)
    limits = []
    if not research and affordable < requested:
        limits.append("capital_limit")
        if fixed_quantity is not None:
            qty = type(qty)(0)
            limits.append("fixed_quantity_unaffordable")
    if instrument is not None and not research:
        maximum = Decimal(str(instrument["max_quantity"]))
        if maximum < qty:
            limits.append("exchange_max_quantity")
        qty = min(qty, maximum)
        step = Decimal(str(instrument["quantity_step"]))
        rounded = (qty / step).to_integral_value(rounding=ROUND_FLOOR) * step
        if rounded < qty:
            limits.append("quantity_step")
        qty = rounded
        if qty < Decimal(str(instrument["min_quantity"])) or qty * entry < Decimal(
            str(instrument["min_notional"])
        ):
            qty = Decimal(0)
            limits.append("exchange_minimum")
    info = {
        k: float(v) if v is not None else None
        for k, v in {
            "equity": balance,
            "requested_risk": budget,
            "requested_risk_pct": 100 * budget / risk_base,
            "unit_stop_risk": unit_risk,
            "risk_based_quantity": requested,
            "capital_limited_quantity": affordable,
            "executed_quantity": qty,
            "planned_risk": qty * unit_risk,
            "effective_risk_pct": 100 * qty * unit_risk / risk_base,
            "risk_budget_utilization_pct": 100 * qty * unit_risk / budget,
            "required_exposure_multiple": requested * entry / balance,
            "permitted_exposure_multiple": cap,
            "actual_exposure_multiple": qty * entry / balance,
            "entry_notional": qty * entry,
            "entry_fee": qty * entry * fee,
        }.items()
    }
    info["limits"] = limits
    if fixed_quantity is not None:
        info["sizing_mode"] = "fixed_quantity"
        info["requested_quantity"] = float(fixed_quantity)
    else:
        info["sizing_mode"] = "rpt_research" if research else "risk_percent_or_cash"
    if initial_risk_base is not None:
        info.update(
            sizing_mode="rpt_initial",
            risk_base=float(risk_base),
            risk_basis="starting_balance",
            current_equity_risk_pct=float(100 * qty * unit_risk / balance),
        )
    return qty, info


def summarize_sizing(trades):
    rows = [t["position_sizing"] for t in trades if "position_sizing" in t]
    if not rows:
        return None
    n = len(rows)
    return {
        "trades_with_evidence": n,
        "research_rpt_trades": sum(
            x.get("sizing_mode") in ("rpt_research", "rpt_initial") for x in rows
        ),
        "fixed_initial_rpt_trades": sum(
            x.get("sizing_mode") == "rpt_initial" for x in rows
        ),
        "capital_limited_trades": sum("capital_limit" in x["limits"] for x in rows),
        "exchange_limited_trades": sum(
            any(k.startswith("exchange_") or k == "quantity_step" for k in x["limits"])
            for x in rows
        ),
        "mean_requested_risk_pct": sum(x["requested_risk_pct"] for x in rows) / n,
        "mean_effective_risk_pct": sum(x["effective_risk_pct"] for x in rows) / n,
        "mean_risk_budget_utilization_pct": sum(
            x["risk_budget_utilization_pct"] for x in rows
        )
        / n,
    }
