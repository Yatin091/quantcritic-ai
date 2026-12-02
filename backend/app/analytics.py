"""Deterministic research metrics and transparent, rule-based diagnostics."""

import math
import numpy as np
from .schemas import INTERVAL_MS
from .position_sizing import summarize_sizing


def summarize(result, timeframe):
    t = result["trades"]
    initial = result["initial_capital"]
    final = result["final_capital"]
    pnl = [x["net_pnl"] for x in t]
    wins = [v for v in pnl if v > 0]
    losses = [v for v in pnl if v < 0]
    curve = np.array([initial] + [x["equity"] for x in result["equity"]])
    peak = np.maximum.accumulate(curve)
    dd = (peak - curve) / peak
    rets = np.diff(curve) / np.maximum(curve[:-1], 1e-12)
    sd = rets.std(ddof=1) if len(rets) > 1 else 0
    sharpe = (
        float(rets.mean() / sd * math.sqrt(365.25 * 86400000 / INTERVAL_MS[timeframe]))
        if sd > 0
        else None
    )
    streak = max_streak = 0
    for v in pnl:
        streak = streak + 1 if v < 0 else 0
        max_streak = max(max_streak, streak)
    regime = {}
    for name in ("trending", "ranging", "unknown"):
        subset = [x["net_pnl"] for x in t if x["market_regime"] == name]
        regime[name] = {
            "trades": len(subset),
            "net_pnl": sum(subset),
            "win_rate_pct": 100 * sum(x > 0 for x in subset) / len(subset)
            if subset
            else None,
        }
    return {
        "position_sizing": summarize_sizing(t),
        "regime_breakdown": regime,
        "total_trades": len(t),
        "net_return_pct": (final / initial - 1) * 100,
        "net_profit": final - initial,
        "win_rate_pct": 100 * len(wins) / len(t) if t else None,
        "max_drawdown_pct": float(dd.max() * 100),
        "profit_factor": sum(wins) / -sum(losses) if losses else None,
        "expectancy": sum(pnl) / len(t) if t else None,
        "sharpe_annualized": sharpe,
        "total_fees": sum(x["fees"] for x in t),
        "max_losing_streak": max_streak,
        "average_r": float(np.mean([x["r_multiple"] for x in t])) if t else None,
        "ambiguous_bars": result["ambiguous_bars"],
        "rejected_entries": result["rejected_entries"],
        "fixed_quantity_unaffordable_entries": result.get(
            "fixed_quantity_unaffordable_entries", 0
        ),
        "conflicting_signals": result.get("conflicting_signals", 0),
    }


def critique(metrics):
    findings = []

    def add(code, detail):
        findings.append({"code": code, "detail": detail})

    sizing = metrics.get("position_sizing")
    if sizing and sizing.get("research_rpt_trades"):
        add(
            "RPT_RESEARCH_MODEL",
            "Fractional risk-normalized quantities; no notional, margin, liquidation, funding or exchange quantity constraints. Results are theoretical and may not be executable with the stated equity. Gaps may exceed planned risk.",
        )
    if sizing and sizing["capital_limited_trades"]:
        add(
            "CAPITAL_CAPPED_RISK",
            f"{sizing['capital_limited_trades']} of {sizing['trades_with_evidence']} trades hit the permitted exposure cap. Mean requested risk {sizing['mean_requested_risk_pct']:.3f}% vs modeled initial stop risk {sizing['mean_effective_risk_pct']:.3f}%. Increasing risk alone may not increase quantity. The exposure limit is not overridden.",
        )
    if metrics.get("fixed_quantity_unaffordable_entries", 0):
        add(
            "FIXED_QUANTITY_UNAFFORDABLE",
            f"{metrics['fixed_quantity_unaffordable_entries']} eligible entries skipped because the requested fixed quantity exceeded permitted buying capacity. No smaller lot or extra leverage was assumed.",
        )
    if metrics["total_trades"] < 30:
        add(
            "SMALL_SAMPLE",
            "Fewer than 30 trades; performance estimates may be unstable.",
        )
    if metrics["net_profit"] <= 0:
        add(
            "NO_NET_EDGE",
            "Strategy did not produce positive net profit in this sample.",
        )
    if metrics["max_drawdown_pct"] > 15:
        add("DRAWDOWN", "Drawdown exceeded the illustrative 15% review threshold.")
    if metrics["total_fees"] > 0 and metrics["net_profit"] <= 0:
        add(
            "COST_SENSITIVITY",
            "Recorded fees contribute to net loss; compare pre-fee P&L and actual cost-stress reruns.",
        )
    elif metrics["net_profit"] > 0 and metrics["total_fees"] > metrics["net_profit"]:
        add(
            "COST_SENSITIVITY",
            "Recorded fees exceed positive net profit; stress test trading costs.",
        )
    if metrics["max_losing_streak"] >= 5:
        add(
            "LOSS_STREAK",
            "At least five consecutive losing trades; test robustness and risk limits.",
        )
    if metrics.get("conflicting_signals", 0):
        add(
            "DIRECTION_CONFLICT",
            "Both LONG and SHORT were true on some signal candles; conflicting entries were skipped.",
        )
    if metrics["ambiguous_bars"]:
        add(
            "INTRABAR_UNCERTAINTY",
            "Some candles hit both stop and target; stop-first assumption applied.",
        )
    for name, row in metrics.get("regime_breakdown", {}).items():
        if name != "unknown" and row["trades"] >= 10 and row["net_pnl"] < 0:
            add(
                "REGIME_WEAKNESS",
                f"{name} entries produced negative net P&L in {row['trades']} trades; investigate a regime filter.",
            )
    if not findings:
        add(
            "NO_THRESHOLD_ALERT",
            "No configured diagnostic threshold breached; this does not establish a reliable edge.",
        )
    return findings
