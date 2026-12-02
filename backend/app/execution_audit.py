"""Independent arithmetic and chronology audit for a saved full CLI backtest.
No exchange request, candles, strategy simulation or model calls. This is a ledger
consistency check, not proof that signals or fills matched original market OHLC.
"""

from __future__ import annotations
import argparse, json, math
from pathlib import Path
from decimal import Decimal, ROUND_CEILING, ROUND_FLOOR
from .schemas import BacktestRequest, INTERVAL_MS
from datetime import datetime, timezone
from .schedule_days import DAYS


def audit_ledger(request, result):
    req = BacktestRequest.model_validate(request)
    s = req.strategy
    settings = req.settings
    fee = settings.fee_bps / 10000
    slip = settings.slippage_bps / 10000
    step = INTERVAL_MS[s.market.timeframe]
    balance = settings.initial_capital
    totals = {}
    issues = []
    checks = 0
    last_exit = None
    days = set()
    fees = 0
    wins = 0

    def verify(name, ok, i=None, actual=None, expected=None):
        nonlocal checks
        checks += 1
        stat = totals.setdefault(name, {"passed": 0, "failed": 0})
        stat["passed" if ok else "failed"] += 1
        if not ok and len(issues) < 100:
            issues.append(
                {"check": name, "trade": i, "actual": actual, "expected": expected}
            )

    def near(name, a, b, i=None):
        verify(
            name, math.isclose(float(a), float(b), rel_tol=1e-8, abs_tol=1e-7), i, a, b
        )

    def fill(raw, side, tick):
        if tick is None:
            return raw * (1 + side * slip)
        d = Decimal(str(raw)) * (1 + side * Decimal(str(slip)))
        t = Decimal(str(tick))
        return float(
            (d / t).to_integral_value(
                rounding=ROUND_CEILING if side == 1 else ROUND_FLOOR
            )
            * t
        )

    near("Initial capital", result["initial_capital"], balance)
    instrument = result.get("instrument", {})
    tick = (
        float(instrument["point_size"])
        if instrument.get("source") == "binance_exchangeInfo"
        else None
    )
    if s.schedule and s.risk.point_size_source == "exchange_tick_size":
        verify("Exchange point metadata", tick is not None)
    from .entry_policy import EntryPolicy

    policy = EntryPolicy(s)
    for i, t in enumerate(result["trades"], 1):
        direction = t["direction"]
        side = 1 if direction == "long" else -1
        entry = t["entry"]
        stop = t["stop"]
        target = t["target"]
        qty = t["quantity"]
        signal = t["signal_timestamp"]
        et = t["entry_timestamp"]
        xt = t["exit_timestamp"]
        sl = s.risk.stop_loss
        tp = s.risk.take_profit
        verify(
            "Valid direction",
            direction in ("long", "short")
            and (s.direction in ("both", "dynamic") or direction == s.direction),
            i,
            direction,
            s.direction,
        )
        verify("Next candle open", et == signal + step, i, et, signal + step)
        verify("Exit after entry", xt >= et, i, xt, et)
        verify(
            "Single open position",
            last_exit is None or et > last_exit,
            i,
            et,
            last_exit,
        )
        last_exit = xt
        verify(
            "Positive quantity and protective levels",
            qty > 0
            and entry > 0
            and stop > 0
            and side * (entry - stop) > 0
            and (
                (tp.type == "none" and target is None)
                or (target is not None and target > 0 and side * (target - entry) > 0)
            ),
            i,
        )
        if sl.type == "percent":
            near(
                "Stop price distance", side * (entry - stop), entry * sl.value / 100, i
            )
        if sl.type == "signal_candle" and t.get("signal_ohlc"):
            bar = t["signal_ohlc"]
            near(
                "Signal candle stop",
                stop,
                (bar["low"] if side == 1 else bar["high"])
                * (1 - side * sl.buffer_percent / 100)
                - side * sl.buffer_price_distance,
                i,
            )
        if sl.type == "reference_level":
            ref = (
                sl.short_reference
                if side == -1 and sl.short_reference is not None
                else sl.reference
            )
            event, field = ref[1:].split(".", 1)
            raw = t.get("events", {}).get(event, {}).get(field)
            verify("Recorded stop reference exists", isinstance(raw, (int, float)), i)
            if isinstance(raw, (int, float)):
                near(
                    "Recorded reference stop",
                    stop,
                    raw * (1 - side * sl.buffer_percent / 100)
                    - side * sl.buffer_price_distance,
                    i,
                )
        if sl.type == "price_distance":
            near("Stop price distance", side * (entry - stop), sl.value, i)
        if sl.type == "fixed_pips":
            near(
                "Stop price distance",
                side * (entry - stop),
                sl.value * s.risk.pip_size,
                i,
            )
        if sl.type == "fixed_points":
            point = float(
                instrument.get(
                    "point_size",
                    s.risk.point_size or result.get("distance_point_size", 0),
                )
            )
            near("Stop price distance", side * (entry - stop), sl.value * point, i)
        if tp.type == "risk_reward":
            near(
                "Target price distance",
                side * (target - entry),
                side * (entry - stop) * tp.value,
                i,
            )
        elif tp.type == "percent":
            near(
                "Target price distance",
                side * (target - entry),
                entry * tp.value / 100,
                i,
            )
        elif tp.type == "price_distance":
            near("Target price distance", side * (target - entry), tp.value, i)
        elif tp.type == "fixed_pips":
            near(
                "Target price distance",
                side * (target - entry),
                tp.value * s.risk.pip_size,
                i,
            )
        elif tp.type == "fixed_points":
            near(
                "Target price distance",
                side * (target - entry),
                tp.value
                * float(
                    instrument.get(
                        "point_size",
                        s.risk.point_size or result.get("distance_point_size", 0),
                    )
                ),
                i,
            )
        near("Entry fee", t["entry_fee"], entry * qty * fee, i)
        unit = side * (entry - fill(stop, -side, tick)) + fee * (
            entry + fill(stop, -side, tick)
        )
        near("Planned stop risk", t["planned_risk"], qty * unit, i)
        verify(
            "Account risk ceiling",
            t["planned_risk"]
            <= s.risk.budget_for(
                balance, unit, initial_capital=settings.initial_capital
            )
            + 1e-6,
            i,
            t["planned_risk"],
            s.risk.budget_for(balance, unit, initial_capital=settings.initial_capital),
        )
        research = s.risk.sizing_policy in ("rpt_research", "rpt_initial")
        fixed_base = s.risk.sizing_policy == "rpt_initial"
        base = settings.initial_capital if fixed_base else balance
        if research:
            near(
                "Exact RPT budget",
                t["planned_risk"],
                base * s.risk.account_risk_percent / 100,
                i,
            )
        else:
            verify(
                "Notional ceiling",
                qty * entry <= balance * s.risk.max_notional_multiple + 1e-6,
                i,
                qty * entry,
                balance * s.risk.max_notional_multiple,
            )
        z = t.get("position_sizing")
        if s.risk.fixed_quantity is not None or research:
            verify("Sizing evidence present", z is not None, i)
        if z is not None:
            budget = s.risk.budget_for(
                balance, unit, initial_capital=settings.initial_capital
            )
            wanted = budget / unit
            affordable = (
                None
                if research
                else balance * s.risk.max_notional_multiple / (entry * (1 + fee))
            )
            expected = wanted if research else min(wanted, affordable)
            if research:
                verify(
                    "RPT research sizing mode",
                    z.get("sizing_mode") == s.risk.sizing_policy,
                    i,
                )
            if s.risk.fixed_quantity is not None:
                verify(
                    "Fixed quantity affordable",
                    wanted <= affordable + 1e-8,
                    i,
                    wanted,
                    affordable,
                )
                verify("Fixed sizing mode", z.get("sizing_mode") == "fixed_quantity", i)
                near(
                    "Requested fixed quantity",
                    z.get("requested_quantity", 0),
                    s.risk.fixed_quantity,
                    i,
                )
            if tick is not None and not research:
                lot = Decimal(str(instrument["quantity_step"]))
                raw = min(
                    Decimal(str(expected)), Decimal(str(instrument["max_quantity"]))
                )
                grid = raw / lot
                nearest = grid.to_integral_value()
                if abs(grid - nearest) < Decimal("1e-9"):
                    grid = nearest
                expected = float(grid.to_integral_value(rounding=ROUND_FLOOR) * lot)
            near("Maximum executable quantity", qty, expected, i)
            if fixed_base:
                verify(
                    "Starting balance risk basis",
                    z.get("risk_basis") == "starting_balance",
                    i,
                )
                near("Starting balance risk base", z.get("risk_base", 0), base, i)
                near(
                    "Current equity risk percent",
                    z.get("current_equity_risk_pct", 0),
                    100 * qty * unit / balance,
                    i,
                )
            for key, value in {
                "equity": balance,
                "requested_risk": budget,
                "requested_risk_pct": 100 * budget / base,
                "unit_stop_risk": unit,
                "risk_based_quantity": wanted,
                "capital_limited_quantity": affordable,
                "executed_quantity": qty,
                "planned_risk": qty * unit,
                "effective_risk_pct": 100 * qty * unit / base,
                "risk_budget_utilization_pct": 100 * qty * unit / budget,
                "required_exposure_multiple": wanted * entry / balance,
                "permitted_exposure_multiple": s.risk.max_notional_multiple,
                "actual_exposure_multiple": qty * entry / balance,
                "entry_notional": qty * entry,
                "entry_fee": qty * entry * fee,
            }.items():
                verify("Sizing evidence " + key, key in z, i)
                if key in z:
                    if value is None or z[key] is None:
                        verify("Sizing " + key, z[key] is value, i, z[key], value)
                    else:
                        near("Sizing " + key, z[key], value, i)
            if research:
                verify("No sizing limits in RPT model", not z.get("limits"), i)
            elif not math.isclose(affordable, wanted, rel_tol=1e-9):
                verify(
                    "Capital cap reason",
                    ("capital_limit" in z.get("limits", [])) == (affordable < wanted),
                    i,
                )
        if t["exit_reason"] in ("time_exit", "condition_exit"):
            verify(
                "Exit next candle open",
                t.get("exit_signal_close_timestamp") == xt
                and t.get("exit_signal_timestamp", 0) + step == xt,
                i,
            )
            if t["exit_reason"] == "time_exit":
                verify(
                    "Holding duration",
                    s.position_exit is not None
                    and xt - et == s.position_exit.max_holding_bars * step,
                    i,
                )
        if s.schedule:
            h, m = map(int, s.schedule.candle_open_time.split(":"))
            verify("Scheduled UTC candle", signal % 86400000 == (h * 60 + m) * 60000, i)
            ev = t.get("entry_evidence", {})
            a, b = ev.get("signal_open"), ev.get("signal_close")
            verify(
                "Scheduled direction evidence",
                a is not None
                and b is not None
                and ((b > a and side == 1) or (b < a and side == -1)),
                i,
            )
        if policy.days is not None:
            verify(
                "Allowed UTC entry weekday",
                DAYS[datetime.fromtimestamp(et / 1000, timezone.utc).weekday()]
                in policy.days,
                i,
            )
        if policy.window:
            verify("Allowed entry session", policy.in_window(et), i)
        if policy.cap is not None:
            verify(
                "Daily entry cap", policy.counts.get(et // 86400000, 0) < policy.cap, i
            )
        policy.record(et)
        fills = t.get("exit_fills")
        if fills:
            near(
                "Exit quantity reconciliation",
                sum(x["quantity"] for x in fills),
                qty,
                i,
            )
            near("Last fill exit price", fills[-1]["price"], t["exit"], i)
            verify("Last fill timestamp", fills[-1]["timestamp"] == xt, i)
            gross = 0.0
            paid = 0.0
            last_fill = et
            for leg in fills:
                q = leg["quantity"]
                p = leg["price"]
                g = side * (p - entry) * q
                f = (p + entry) * q * fee
                verify(
                    "Fill chronology and quantity",
                    last_fill <= leg["timestamp"] <= xt and q > 0,
                    i,
                )
                last_fill = leg["timestamp"]
                near("Fill gross P&L", leg["gross_pnl"], g, i)
                near("Fill fee allocation", leg["fees"], f, i)
                near("Fill net P&L", leg["net_pnl"], g - f, i)
                gross += g
                paid += f
            if "weighted_exit_price" in t:
                near(
                    "Weighted exit price",
                    t["weighted_exit_price"],
                    sum(x["price"] * x["quantity"] for x in fills) / qty,
                    i,
                )
            old = stop
            old_time = et
            for change in t.get("stop_history", []):
                when = change["effective_timestamp"]
                level = change["stop"]
                verify(
                    "Stop never loosens", side * (level - old) >= -1e-8, i, level, old
                )
                verify("Stop chronology", old_time <= when <= xt, i, when, xt)
                if change["reason"] != "initial_stop":
                    verify(
                        "Stop effective next candle",
                        when == change.get("confirmed_bar_timestamp", -step) + step,
                        i,
                    )
                mg = s.risk.exit_management
                if change["reason"] == "profit_lock":
                    lock = (
                        next(
                            (
                                p
                                for p in mg.stop_locks
                                if math.isclose(
                                    p.trigger_r, change.get("trigger_r", -1)
                                )
                                and math.isclose(p.lock_r, change.get("lock_r", -1))
                                and p.trigger_mode == change.get("trigger_mode")
                            ),
                            None,
                        )
                        if mg
                        else None
                    )
                    verify("Profit lock configured", lock is not None, i)
                    if lock:
                        near(
                            "Profit lock price",
                            level,
                            entry + side * abs(entry - stop) * lock.lock_r,
                            i,
                        )
                        verify(
                            "Recorded profit lock trigger",
                            side * (change.get("trigger_price", entry) - entry)
                            >= lock.trigger_r * abs(entry - stop) - 1e-8,
                            i,
                        )
                if change["reason"] == "trailing_stop" and "basis_price" in change:
                    tr = mg.trailing_stop if mg else None
                    verify("Trailing rule configured", tr is not None, i)
                    if tr:
                        basis = change["basis_price"]
                        distance = change["distance"]
                        verify(
                            "Trailing basis and activation metadata",
                            change.get("trail_basis") == tr.basis
                            and change.get("activation_mode") == tr.activation_mode
                            and math.isclose(
                                change.get("activation_r", -1), tr.activation_r
                            ),
                            i,
                        )
                        if tr.type != "atr":
                            near(
                                "Trailing distance",
                                distance,
                                {
                                    "risk_multiple": abs(entry - stop) * tr.value,
                                    "percent": basis * tr.value / 100,
                                    "price_distance": tr.value,
                                }[tr.type],
                                i,
                            )
                        near("Trailing stop level", level, basis - side * distance, i)
                old = level
                old_time = when
        else:
            gross = side * (t["exit"] - entry) * qty
            paid = (t["exit"] + entry) * qty * fee
        net = gross - paid
        near("Gross P&L", t["gross_pnl"], gross, i)
        near("Total trade fees", t["fees"], paid, i)
        near("Net P&L", t["net_pnl"], net, i)
        near("Realized R", t["r_multiple"], net / t["planned_risk"], i)
        balance += net
        fees += paid
        wins += int(net > 0)
    near("Final capital", result["final_capital"], balance)
    if result.get("equity"):
        near("Final equity", result["equity"][-1]["equity"], balance)
    if result.get("metrics"):
        metrics = result["metrics"]
        near("Metric fees", metrics["total_fees"], fees)
        near(
            "Metric net profit",
            metrics["net_profit"],
            balance - settings.initial_capital,
        )
        near("Metric total trades", metrics["total_trades"], len(result["trades"]))
        if result["trades"]:
            near(
                "Metric win rate",
                metrics["win_rate_pct"],
                100 * wins / len(result["trades"]),
            )
    failed = sum(v["failed"] for v in totals.values())
    return {
        "status": "PASS" if not failed else "FAIL",
        "trades": len(result["trades"]),
        "checks": checks,
        "failed": failed,
        "groups": totals,
        "first_100_issues": issues,
        "scope": "Independent saved-ledger arithmetic, position limits and chronology only. No verification of original OHLC, intrabar fills, signal completeness, or actual execution. Use exact original request and full CLI result.",
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("request", type=Path)
    p.add_argument("result", type=Path)
    p.add_argument("--output", type=Path)
    a = p.parse_args()
    r = audit_ledger(
        json.loads(a.request.read_text()), json.loads(a.result.read_text())
    )
    raw = json.dumps(r, indent=2, allow_nan=False)
    print(raw)
    if a.output:
        a.output.write_text(raw + "\n")
    raise SystemExit(0 if r["status"] == "PASS" else 1)


if __name__ == "__main__":
    main()
