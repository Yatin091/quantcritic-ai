"""Evidence-first research analysis. No model-written metrics or market-data persistence."""

from __future__ import annotations
import argparse
import hashlib
import json
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from html import escape
from .schemas import BacktestRequest
from .research_presentation import key_observations, curve_svg, evidence_svg, label
from .research_v4 import FilterSpec, ResearchOptions, research_v4


def evidence_specs(strategy, metrics, count):
    """Fixed, transparent hypotheses prioritized by development evidence only.
    Two-sided variants mirror directional filters; ADX is shared.
    """
    long = strategy.direction != "short"

    def make(ind, period, op, threshold, reason="Controlled entry filter."):
        return FilterSpec(
            indicator=ind,
            period=period,
            operator=op,
            threshold=threshold,
            rationale=reason,
        )

    specs = [
        make("ADX", 14, "less_than", 25),
        make("ADX", 14, "greater_than", 25),
        make("EMA", 200, "greater_than" if long else "less_than", None),
        make("RSI", 14, "less_than" if long else "greater_than", 65 if long else 35),
        make("RANGE_POSITION", 14, "less_than" if long else "greater_than", 0.5),
        make("SMA", 50, "greater_than" if long else "less_than", None),
        make("ADX", 14, "greater_than", 20),
        make("ADX", 14, "less_than", 20),
        make("ADX", 14, "greater_than", 30),
        make("RSI", 14, "less_than" if long else "greater_than", 60 if long else 40),
        make("EMA", 50, "greater_than" if long else "less_than", None),
    ]
    regimes = metrics.get("regime_breakdown", {})

    def average(name):
        x = regimes.get(name, {})
        return x.get("net_pnl", 0) / x["trades"] if x.get("trades", 0) >= 10 else None

    t, r = average("trending"), average("ranging")
    if t is not None and r is not None and r < t:
        specs[0], specs[1] = specs[1], specs[0]
    return specs[:count]


def _number(n):
    return "—" if n is None else f"{n:,.2f}"


def _finding(code, severity, title, detail, action):
    return dict(code=code, severity=severity, title=title, detail=detail, action=action)


def findings(m, label):
    """Observations, not claims of causal identification."""
    out = []
    n = m["total_trades"]
    net = m["net_profit"]
    fees = m["total_fees"]
    prefee = net + fees
    if net <= 0:
        out.append(
            _finding(
                "NEGATIVE_NET",
                "high",
                "No positive net edge",
                f"{label}: net P&L {_number(net)}, expectancy {_number(m.get('expectancy'))} per closed trade across {n} trades.",
                "Test a controlled hypothesis; do not treat a relative improvement as profitability.",
            )
        )
    if fees > 0:
        if net < 0 and prefee > 0:
            description = "Net loss becomes positive when recorded fees are added back (without changing fills or sizing)."
        elif net < 0 and prefee <= 0:
            description = "Even adding back recorded fees leaves nonpositive P&L; fees alone do not explain the loss."
        else:
            description = (
                "Fees reduce realized P&L; sensitivity requires actual reruns."
            )
        out.append(
            _finding(
                "COST_ATTRIBUTION",
                "high" if net < 0 else "info",
                "Trading cost attribution",
                f"{label}: recorded fees {_number(fees)}; P&L before recorded fees {_number(prefee)}. {description} Slippage is already embedded in fills.",
                "Review cost stress results; fee add-back is accounting, not a zero-fee backtest.",
            )
        )
    if n < 30:
        out.append(
            _finding(
                "SAMPLE",
                "high",
                "Limited sample",
                f"{label}: only {n} trades, below the illustrative 30-trade review threshold.",
                "Collect more independent observations; do not optimize on a small sample.",
            )
        )
    if m["max_drawdown_pct"] > 15:
        out.append(
            _finding(
                "DRAWDOWN",
                "high",
                "Drawdown exceeds review threshold",
                f"{label}: max equity drawdown {_number(m['max_drawdown_pct'])}%, above 15%.",
                "Check risk limits and stability; a lower drawdown after filtering may simply reflect less exposure.",
            )
        )
    for regime, x in m.get("regime_breakdown", {}).items():
        if regime != "unknown" and x["trades"] >= 10 and x["net_pnl"] < 0:
            out.append(
                _finding(
                    "REGIME_" + regime.upper(),
                    "medium",
                    f"Losses in {regime} regime",
                    f"{label}: {x['trades']} trades, net P&L {_number(x['net_pnl'])}, average {_number(x['net_pnl'] / x['trades'])}. Regime is an entry-time diagnostic.",
                    "Test a regime filter on development and validation; attribution does not establish causality.",
                )
            )
    if m.get("ambiguous_bars", 0):
        out.append(
            _finding(
                "AMBIGUITY",
                "medium",
                "Intrabar execution uncertainty",
                f"{label}: {m['ambiguous_bars']} ambiguous bars; conservative engine ordering applied.",
                "Test finer execution data if available; OHLC cannot establish the actual order of touches.",
            )
        )
    if m.get("max_losing_streak", 0) >= 5:
        out.append(
            _finding(
                "LOSS_STREAK",
                "medium",
                "Consecutive losses",
                f"{label}: maximum losing streak {m['max_losing_streak']}.",
                "Review bootstrap distribution and risk tolerance; no prediction implied.",
            )
        )
    return out or [
        _finding(
            "NO_ALERT",
            "info",
            "No configured diagnostic alert",
            f"{label}: no selected review thresholds breached.",
            "This is not proof of edge; review holdout, costs and robustness.",
        )
    ]


def comparison(a, b):
    keys = (
        "net_return_pct",
        "net_profit",
        "max_drawdown_pct",
        "win_rate_pct",
        "profit_factor",
        "total_trades",
        "total_fees",
        "expectancy",
        "average_r",
    )
    return {
        k: {
            "original": a.get(k),
            "selected": b.get(k),
            "delta": None if a.get(k) is None or b.get(k) is None else b[k] - a[k],
        }
        for k in keys
    }


def analyze(report):
    original = next(e for e in report["experiments"] if e["id"] == "original")
    selected = next(
        e
        for e in report["experiments"]
        if e["id"] == report["selection"]["selected_id"]
    )
    va, vb = original["validation"], selected["validation"]
    ha, hb = (
        report["final_holdout"]["original"],
        report["final_holdout"]["selected_only"],
    )
    robustness = report["robustness"]["checks"]
    minimum = report["options"]["min_trades"]
    relative = selected["id"] != "original"
    if min(vb["total_trades"], hb["total_trades"]) < minimum:
        verdict = "INSUFFICIENT_DATA"
    elif min(vb["net_return_pct"], hb["net_return_pct"]) <= 0:
        verdict = "NO_VALIDATED_EDGE"
    elif relative and (
        hb["net_return_pct"] <= ha["net_return_pct"]
        or hb["max_drawdown_pct"] > ha["max_drawdown_pct"]
    ):
        verdict = "IMPROVEMENT_NOT_CONFIRMED"
    elif not all(robustness.values()):
        verdict = "FRAGILE_POSITIVE_RESULT"
    else:
        verdict = "POSITIVE_IN_TESTS_NOT_PROVEN"
    obs = findings(original["development"], "Original development") + findings(
        vb, "Selected validation"
    )
    if relative and verdict == "IMPROVEMENT_NOT_CONFIRMED":
        obs.append(
            _finding(
                "HOLDOUT_RELATIVE",
                "high",
                "Validation improvement did not confirm on holdout",
                "Selected variant did not beat original holdout return without increasing drawdown.",
                "Do not reselect using this holdout. Collect a new evaluation period.",
            )
        )
    if not all(robustness.values()):
        obs.append(
            _finding(
                "ROBUSTNESS",
                "medium",
                "Robustness checks failed",
                ", ".join(k.replace("_", " ") for k, v in robustness.items() if not v),
                "Treat these as limitations, not a probability of success.",
            )
        )
    folds = report["walk_forward"]["folds"]
    wins = sum(
        f["test_metrics"]["net_return_pct"] > f["original_test"]["net_return_pct"]
        for f in folds
    )
    return {
        "verdict": verdict,
        "selection_locked_before_holdout": True,
        "selected_is_variant": relative,
        "summary": f"{verdict.replace('_', ' ')}. Selected validation return {_number(vb['net_return_pct'])}%; holdout {_number(hb['net_return_pct'])}%. Original holdout {_number(ha['net_return_pct'])}%.",
        "comparisons": {
            "development": comparison(original["development"], selected["development"]),
            "validation": comparison(va, vb),
            "holdout": comparison(ha, hb),
        },
        "findings": obs,
        "walk_forward_relative_wins": wins,
        "walk_forward_folds": len(folds),
        "decision_note": "Selection is relative and locked before final holdout. Holdout is diagnostic only; no candidate is reselected. No claim of future returns.",
        "limitations": [
            "Prior exposure to historical dates can contaminate holdout independence.",
            "Experiments test bounded indicator parameters, entry filters, schedule, protective-distance, or price-action changes, not unrestricted optimization.",
            "Trading funding and exchange-specific non-scheduled quantity rounding are not modeled.",
            *(
                [
                    "RPT research uses theoretical fractional quantities without exposure caps, margin or liquidation; reported results may not be executable with the stated equity."
                ]
                if original["strategy"]["risk"].get("sizing_policy")
                in ("rpt_research", "rpt_initial")
                else []
            ),
            "OHLC fills and regime labels are approximations; synthetic results are not market evidence.",
            "Multiple comparisons and a small set of hypotheses limit inference.",
        ],
    }


def memory_path():
    return Path(
        os.environ.get(
            "QUANTCRITIC_RESEARCH_DB",
            str(Path(__file__).resolve().parents[1] / ".quantcritic/research.db"),
        )
    )


def record_experience(report):
    """Store aggregate outcomes only. No candles, raw prompts, DSL, trade logs or API credentials.
    Memory is never used for candidate generation/ranking, avoiding hidden holdout reuse.
    """
    if os.environ.get("QUANTCRITIC_RESEARCH_MEMORY", "1") == "0":
        return {"status": "disabled", "recent": []}
    original = next(x for x in report["experiments"] if x["id"] == "original")[
        "strategy"
    ]
    stable = {k: v for k, v in original.items() if k != "name"}
    strategy_key = hashlib.sha256(
        json.dumps(stable, sort_keys=True).encode()
    ).hexdigest()
    identity = hashlib.sha256(
        json.dumps(
            [
                strategy_key,
                report["data_source"],
                report["dataset"]["sha256"],
                report["settings"],
                report["options"],
                report["experiments"],
            ],
            sort_keys=True,
        ).encode()
    ).hexdigest()
    selected = report["analyst"]
    data = {
        "dataset_sha256": report["dataset"]["sha256"],
        "source": report["data_source"],
        "symbol": original["market"]["symbol"],
        "timeframe": original["market"]["timeframe"],
        "verdict": selected["verdict"],
        "selected_id": report["selection"]["selected_id"],
        "validation_return_pct": selected["comparisons"]["validation"][
            "net_return_pct"
        ]["selected"],
        "holdout_return_pct": selected["comparisons"]["holdout"]["net_return_pct"][
            "selected"
        ],
        "experiments": [
            {
                "id": e["id"],
                "indicator": e["hypothesis"]["indicator"] if e["hypothesis"] else None,
                "validation_return_pct": e["validation"]["net_return_pct"],
                "selected": e["selected"],
                "rejection_reasons": e["rejection_reasons"],
            }
            for e in report["experiments"]
        ],
    }
    path = memory_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        fd = os.open(path, os.O_CREAT | os.O_WRONLY, 0o600)
        os.close(fd)
    with sqlite3.connect(path, timeout=5) as db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS experience (id TEXT PRIMARY KEY, strategy_key TEXT NOT NULL, created TEXT NOT NULL, summary TEXT NOT NULL)"
        )
        previous = db.execute(
            "SELECT created,summary FROM experience WHERE strategy_key=? AND id<>? ORDER BY created DESC LIMIT 5",
            (strategy_key, identity),
        ).fetchall()
        inserted = (
            db.execute(
                "INSERT OR IGNORE INTO experience VALUES (?,?,?,?)",
                (
                    identity,
                    strategy_key,
                    datetime.now(timezone.utc).isoformat(),
                    json.dumps(data, allow_nan=False),
                ),
            ).rowcount
            == 1
        )
    return {
        "status": "recorded" if inserted else "already_recorded",
        "run_id": identity,
        "recent": [{"created": t, **json.loads(s)} for t, s in previous],
        "note": "Audit history only. Prior outcomes never influence selection or AI hypotheses.",
    }


def research_v9(req, use_ai=False, options=None, progress=None):
    result = research_v4(req, use_ai, options, progress, analyst=True)
    result["version"] = "0.9.0"
    result["presentation_version"] = "1.0.2"
    result["analyst"] = analyze(result)
    result["analyst"]["key_observations"] = key_observations(result)
    result["selection"]["verdict"] = result["analyst"]["verdict"]
    result["report"]["summary"] = result["analyst"]["summary"]
    try:
        result["experience"] = record_experience(result)
    except (OSError, sqlite3.Error):
        result["experience"] = {
            "status": "unavailable",
            "recent": [],
            "note": "Research completed; local summary could not be persisted.",
        }
    if progress:
        progress("Generating research report and evidence")
    result["report"]["html"] = render_html(result)
    return result


def render_html(r):
    e = lambda x: escape(str(x), quote=True)

    def table(headers, rows):
        return (
            "<table><thead><tr>"
            + "".join("<th>" + e(x) + "</th>" for x in headers)
            + "</tr></thead><tbody>"
            + "".join(
                "<tr>" + "".join("<td>" + e(x) + "</td>" for x in row) + "</tr>"
                for row in rows
            )
            + "</tbody></table>"
        )

    def block(title, body):
        return "<h2>" + e(title) + "</h2>" + body

    def date(t):
        return datetime.fromtimestamp(t / 1000, timezone.utc).strftime(
            "%Y-%m-%d %H:%M UTC"
        )

    a = r["analyst"]
    orig = next(x for x in r["experiments"] if x["id"] == "original")
    selected = next(x for x in r["experiments"] if x["selected"])
    d = r["dataset"]
    h = a["comparisons"]["holdout"]
    curves = r["final_holdout"].get("curves", {})
    css = """@page{size:A4;margin:14mm;@bottom-center{content:"QuantCritic AI  |  " counter(page) " / " counter(pages);font-size:9px;color:#526477}}*{box-sizing:border-box}body{font:14px/1.45 system-ui,sans-serif;color:#182b3b;background:#fff;margin:36px auto;max-width:940px;padding:0 24px}header{border-bottom:2px solid #087c70;padding-bottom:12px;margin-bottom:18px}h1{font-size:27px;line-height:1.2;margin:8px 0}h2{font-size:18px;margin:19px 0 8px;border-bottom:1px solid #dbe4ea;padding-bottom:5px}h3{font-size:14px;margin:12px 0 5px}p{margin:6px 0}small,.muted{color:#526477}.eyebrow{font-weight:700;letter-spacing:1.4px;color:#087c70;font-size:11px}.verdict{border:1px solid #b8c9ce;border-left:4px solid #087c70;padding:12px;background:#f4f8f8}.kpis{display:grid;grid-template-columns:repeat(3,1fr);gap:8px;margin:10px 0}.kpi{padding:10px;border:1px solid #dbe4ea}.kpi b{display:block;font-size:21px}.negative{color:#b4233a}table{border-collapse:collapse;width:100%;font-size:12px;margin:8px 0 12px}td,th{overflow-wrap:anywhere;border-bottom:1px solid #dbe4ea;padding:6px;text-align:left;vertical-align:top}th{background:#edf3f5}pre{white-space:pre-wrap;overflow-wrap:anywhere;font-size:10px;background:#f4f7f9;padding:12px}article,figure{margin:10px 0}figure{border:1px solid #dbe4ea;padding:8px}figure svg{width:100%;height:auto}figcaption{font-size:11px;color:#526477}ul{padding-left:18px;margin:7px 0}li{margin:3px 0}code{overflow-wrap:anywhere}.legend{font-size:11px;color:#526477}.legend b:first-child{color:#356a9a}.legend b:last-child{color:#087c70}.section{margin-bottom:22px}.footer{border-top:1px solid #dbe4ea;padding-top:10px;margin-top:20px;font-size:11px;color:#526477}@media print{body{margin:0;padding:0;max-width:none;font-size:10.5px}h1{font-size:22px}h2{font-size:15px;break-after:avoid}h3{break-after:avoid}table{font-size:9.5px}thead{display:table-header-group}tr,figure,.kpis,.verdict{break-inside:avoid}pre{font-size:8px}.screen-only{display:none}details{display:none}.section{margin-bottom:12px}figure svg{max-height:145px}*{print-color-adjust:exact;-webkit-print-color-adjust:exact}}"""
    parts = [
        '<!doctype html><html lang="en"><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="default-src &#39;none&#39;; style-src &#39;unsafe-inline&#39;"><meta name="viewport" content="width=device-width,initial-scale=1"><title>QuantCritic | Research report</title><style>'
        + css
        + "</style><body>"
    ]
    parts.append(
        '<header><div class="eyebrow">QUANTCRITIC AI / RESEARCH NOTE / V1.0.0</div><h1>'
        + e(orig["strategy"]["name"])
        + '</h1><p class="muted">'
        + e(r["data_source"].upper())
        + " · "
        + e(d["timeframe"])
        + " · "
        + e(date(d["start_ms"]))
        + " → "
        + e(date(d["end_ms_exclusive"]))
        + " (exclusive)</p></header>"
    )
    parts.append(
        '<div class="verdict"><b>'
        + e(a["verdict"].replace("_", " "))
        + "</b><p>"
        + e(a["summary"])
        + "</p><small>"
        + e(a["decision_note"])
        + "</small></div>"
    )
    parts.append(
        '<div class="kpis">'
        + "".join(
            '<div class="kpi"><small>' + e(k) + "</small><b>" + e(v) + "</b></div>"
            for k, v in [
                ("Selected holdout", _number(h["net_return_pct"]["selected"]) + "%"),
                ("Return change", _number(h["net_return_pct"]["delta"]) + " pp"),
                ("Robustness checklist", _number(r["robustness"]["score_pct"]) + "%"),
            ]
        )
        + "</div>"
    )
    parts.append(
        block(
            "Key research findings",
            "<ul>"
            + "".join(
                "<li>" + e(x) + "</li>"
                for x in a.get("key_observations", key_observations(r))
            )
            + "</ul>",
        )
    )
    parts.append(
        block(
            "Original versus selected",
            '<p class="muted">Final holdout · '
            + e(date(r["final_holdout"]["start_timestamp"]))
            + " onward. Independent account starting capital for each strategy.</p>"
            + table(
                ["Metric", "Original", "Selected", "Change"],
                [
                    [
                        k.replace("_", " "),
                        _number(v["original"]),
                        _number(v["selected"]),
                        _number(v["delta"]),
                    ]
                    for k, v in h.items()
                ],
            ),
        )
    )
    if curves:
        parts.append(
            '<div class="legend"><b>Original</b> / <b>Selected</b> · same UTC time axis · sampled from full mark-to-market equity</div>'
        )
        for field, title in [
            ("return", "Holdout cumulative return"),
            ("drawdown", "Holdout drawdown"),
        ]:
            parts.append(
                "<figure><h3>"
                + title
                + "</h3>"
                + curve_svg(curves, field)
                + "<figcaption>Full series used for metrics; display preserves local extrema.</figcaption></figure>"
            )
    parts.append(
        block(
            "Cost attribution and validation context",
            table(
                [
                    "Period / strategy",
                    "Net P&L",
                    "Recorded fees",
                    "P&L before fees",
                    "Trades",
                ],
                [
                    [
                        period + " / " + name,
                        _number(m["net_profit"]),
                        _number(m["total_fees"]),
                        _number(m["net_profit"] + m["total_fees"]),
                        m["total_trades"],
                    ]
                    for period, key in [
                        ("Development", "development"),
                        ("Validation", "validation"),
                    ]
                    for name, m in [
                        ("Original", orig[key]),
                        ("Selected", selected[key]),
                    ]
                ],
            )
            + '<p class="muted">Adding fees back is accounting at unchanged fills and sizing, not a zero-fee backtest. Slippage remains embedded in fills.</p>',
        )
    )
    parts.append(
        block(
            "Experiment evidence",
            table(
                ["Candidate", "Dev %", "Validation %", "DD %", "Trades", "Decision"],
                [
                    [
                        label(x),
                        _number(x["development"]["net_return_pct"]),
                        _number(x["validation"]["net_return_pct"]),
                        _number(x["validation"]["max_drawdown_pct"]),
                        x["validation"]["total_trades"],
                        "Selected"
                        if x["selected"]
                        else "; ".join(x["rejection_reasons"]) or "Baseline",
                    ]
                    for x in r["experiments"]
                ],
            ),
        )
    )
    parts.append(
        "<p><b>Selection:</b> "
        + e(label(selected))
        + " · "
        + e(r["selection"]["rule"])
        + "</p>"
    )
    if r.get("proposal_warning"):
        parts.append("<p>" + e(r["proposal_warning"]) + "</p>")
    screening = r.get("hypothesis_screening")
    if screening:
        parts.append(
            '<p class="muted">'
            + e(
                f"Evaluated {screening['evaluated']} of {screening['requested']} requested hypotheses. Controlled candidates preserve sizing. Explanations are derived from executable rules, not model prose."
            )
            + "</p>"
        )
    if screening and screening.get("follow_up"):
        f = screening["follow_up"]
        parts.append(
            '<p class="muted">'
            + e(
                "Development-only follow-up: "
                + f["status"]
                + ". "
                + f.get("scope", f.get("reason", ""))
            )
            + "</p>"
        )
    if screening and screening["rejected"]:
        parts.append(
            '<details class="screen-only"><summary>Screened hypotheses</summary>'
            + table(
                ["Filter", "Reason"],
                [[x["hypothesis"], x["reason"]] for x in screening["rejected"]],
            )
            + "</details>"
        )
    parts.append(
        block(
            "Robustness and cost sensitivity",
            table(
                ["Check", "Outcome"],
                [
                    [k.replace("_", " "), "Pass" if v else "Fail"]
                    for k, v in r["robustness"]["checks"].items()
                ],
            )
            + table(
                ["Scenario", "Fee bps", "Slip bps", "Validation return %"],
                [
                    [
                        x["scenario"],
                        x["fee_bps"],
                        x["slippage_bps"],
                        _number(x.get("metrics", {}).get("net_return_pct"))
                        if x["status"] == "OK"
                        else x["status"],
                    ]
                    for x in r["cost_stress"]["scenarios"]
                ],
            ),
        )
    )
    parts.append(
        block(
            "Walk-forward diagnostics",
            "<p>"
            + e(r["walk_forward"]["warning"])
            + "</p>"
            + table(
                ["Fold", "Selected", "Original %", "Test %"],
                [
                    [
                        x["fold"],
                        x["selected_id"],
                        _number(x["original_test"]["net_return_pct"]),
                        _number(x["test_metrics"]["net_return_pct"]),
                    ]
                    for x in r["walk_forward"]["folds"]
                ],
            ),
        )
    )
    mc = r["monte_carlo"]
    parts.append(
        block(
            "Conditional bootstrap and sensitivity",
            table(
                ["Statistic", "Value"],
                [
                    [
                        k.replace("_", " "),
                        _number(v) if isinstance(v, (float, int)) else v,
                    ]
                    for k, v in mc.items()
                ],
            )
            + table(
                ["Neighbor", "Validation %", "DD %"],
                [
                    [
                        label({"hypothesis": x["hypothesis"]}),
                        _number(x["metrics"]["net_return_pct"]),
                        _number(x["metrics"]["max_drawdown_pct"]),
                    ]
                    for x in r["sensitivity"]["neighbors"]
                ],
            ),
        )
    )
    parts.append(
        block(
            "Holdout trade examples",
            "<p>First chronological profitable and non-profitable trade per strategy if available. Not a representative sample. Initial SL, final target and actual entry/last exit shown; managed stop and fill histories remain in the JSON.</p>",
        )
    )
    for side, examples in r["final_holdout"].get("trade_examples", {}).items():
        for t in examples:
            chart = t.get("chart")
            parts.append(
                "<figure><h3>"
                + e(
                    side.title()
                    + " · "
                    + t["direction"].upper()
                    + " · Net P&L "
                    + _number(t["net_pnl"])
                )
                + "</h3>"
            )
            if chart:
                parts.append(
                    evidence_svg(chart, t)
                    + "<figcaption>Display interval "
                    + e(chart["display_ms"] // 60000)
                    + " min; execution "
                    + e(d["timeframe"])
                    + (". Partial edge buckets." if chart["partial_edges"] else ".")
                    + " Entry/exit markers are execution bars, not intrabar timestamps.</figcaption>"
                )
            parts.append(
                "<p>"
                + e(date(t["entry_timestamp"]))
                + " → "
                + e(date(t["exit_timestamp"]))
                + " · "
                + e(t["exit_reason"])
                + " · fees "
                + e(_number(t["fees"]))
                + "</p></figure>"
            )
    parts.append(
        block(
            "Research design and Limitations",
            table(
                ["Parameter", "Value"],
                [
                    ["Candles", d["candles"]],
                    ["Dataset SHA-256", d["sha256"]],
                    ["Development / validation / holdout", str(r["splits"])],
                    ["Hypotheses", r["proposal_source"]],
                    ["Capital", r["settings"]["initial_capital"]],
                    [
                        "Fee / slippage (bps per fill)",
                        f"{r['settings']['fee_bps']} / {r['settings']['slippage_bps']}",
                    ],
                    ["Evaluations", r["report"]["backtest_evaluations"]],
                ],
            )
            + "<ul>"
            + "".join(
                "<li>" + e(x) + "</li>" for x in [r["warning"], *a["limitations"]]
            )
            + "</ul>",
        )
    )
    parts.append(
        "<details><summary>Detailed quantitative findings</summary>"
        + "".join(
            "<article><b>"
            + e(x["title"])
            + "</b><p>"
            + e(x["detail"])
            + "</p><small>"
            + e(x["action"])
            + "</small></article>"
            for x in a["findings"]
        )
        + "</details>"
    )
    parts.append(
        '<details class="screen-only"><summary>Reproducible strategy rules — Original DSL / Selected DSL</summary><h3>Original DSL</h3><pre>'
        + e(json.dumps(orig["strategy"], indent=2))
        + "</pre><h3>Selected DSL</h3><pre>"
        + e(json.dumps(selected["strategy"], indent=2))
        + '</pre></details><p class="footer">Research simulation only · No live orders · Export JSON for full reproducibility · No investment recommendation.</p></body></html>'
    )
    return "\n".join(parts)


def main():
    from dotenv import load_dotenv

    load_dotenv()
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("request", type=Path)
    p.add_argument("--ai", action="store_true")
    p.add_argument("--experiments", type=int, default=3)
    p.add_argument("--folds", type=int, default=3)
    p.add_argument("--simulations", type=int, default=1000)
    p.add_argument("--min-trades", type=int, default=10)
    p.add_argument("--output", type=Path)
    p.add_argument("--html", type=Path)
    args = p.parse_args()
    req = BacktestRequest.model_validate_json(args.request.read_text())
    r = research_v9(
        req,
        args.ai,
        ResearchOptions(
            experiments=args.experiments,
            folds=args.folds,
            simulations=args.simulations,
            min_trades=args.min_trades,
        ),
    )
    if args.output:
        args.output.write_text(json.dumps(r, indent=2, allow_nan=False))
    if args.html:
        args.html.write_text(r["report"]["html"])
    print(
        json.dumps(
            {
                "analyst": r["analyst"],
                "proposal_source": r["proposal_source"],
                "experience": r["experience"]["status"],
                "evaluations": r["report"]["backtest_evaluations"],
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
