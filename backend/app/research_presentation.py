"""Bounded, measured research evidence; no refetch, no additional optimization."""

from datetime import datetime, timezone
from html import escape
from bisect import bisect_left
import math


def curve(rows, initial, limit=800):
    peak = initial
    points = []
    for r in rows:
        v = r["equity"]
        peak = max(peak, v)
        points.append([r["timestamp"], 100 * (v / initial - 1), 100 * (1 - v / peak)])
    if len(points) <= limit:
        return points
    stride = math.ceil(len(points) / max(1, (limit - 2) // 4))
    ids = {0, len(points) - 1}
    for i in range(0, len(points), stride):
        idx = range(i, min(i + stride, len(points)))
        ids.update(
            (
                i,
                min(idx, key=lambda j: points[j][1]),
                max(idx, key=lambda j: points[j][1]),
                max(idx, key=lambda j: points[j][2]),
            )
        )
    return [points[j] for j in sorted(ids)]


def trade_chart(candles, trade, step, start, limit=140):
    # Trade only, with up to 12 native bars of context; never omit middle candles.
    a = trade["entry_bar"]
    b = trade["exit_bar"]
    lo = max(start, a - 12)
    hi = min(len(candles), b + 13)
    if not start <= a <= b < len(candles):
        raise ValueError("Trade evidence indices outside holdout")
    span = hi - lo
    mult = max(1, math.ceil(span / max(1, limit - 2)))
    width = step * mult
    rows = []
    for i in range(lo, hi):
        c = candles[i]
        ts = c.timestamp // width * width
        if not rows or rows[-1][0] != ts:
            rows.append([ts, c.open, c.high, c.low, c.close])
        else:
            r = rows[-1]
            r[2] = max(r[2], c.high)
            r[3] = min(r[3], c.low)
            r[4] = c.close
    return {
        "bars": rows,
        "display_ms": width,
        "native_ms": step,
        "partial_edges": candles[lo].timestamp % width != 0
        or (candles[hi - 1].timestamp + step) % width != 0,
    }


def key_observations(report):
    a = report["analyst"]
    c = a["comparisons"]["holdout"]
    o = lambda k: c[k]["original"]
    s = lambda k: c[k]["selected"]
    out = []
    if (
        a["selected_is_variant"]
        and o("net_return_pct") < s("net_return_pct")
        and s("total_trades") < o("total_trades")
    ):
        if (
            o("expectancy") is not None
            and s("expectancy") is not None
            and s("expectancy") < o("expectancy")
        ):
            out.append(
                "Lower aggregate losses or higher total return coincided with fewer trades, but expectancy per trade worsened. Trade quality improvement is not established."
            )
        else:
            out.append(
                "Relative return improved with fewer trades. Reduced exposure may contribute; this comparison does not identify causality."
            )
    if s("net_return_pct") <= 0:
        out.append(
            "Selected holdout return is nonpositive. Do not interpret a smaller loss as a positive trading edge."
        )
    if s("total_trades") < 30:
        out.append(
            f"Selected holdout contains only {s('total_trades')} closed trades; inference is limited."
        )
    if (
        o("profit_factor") is not None
        and s("profit_factor") is not None
        and s("profit_factor") < o("profit_factor")
    ):
        out.append("Holdout profit factor deteriorated relative to the original.")
    if not out:
        out.append(
            "Compare return, drawdown and trade quality jointly; historical relative performance is not a forecast."
        )
    return out


def label(exp):
    h = exp.get("hypothesis")
    if not h:
        return "Original strategy"
    if h.get("label"):
        return h["label"]
    op = {
        "greater_than": ">",
        "less_than": "<",
        "greater_or_equal": "≥",
        "less_or_equal": "≤",
    }.get(h["operator"], h["operator"].replace("_", " "))
    return (
        f"Price {op} {h['indicator']}({h['period']})"
        if h["threshold"] is None
        else f"{h['indicator']}({h['period']}) {op} {h['threshold']}"
    )


def evidence_svg(chart, trade):
    rows = chart["bars"]
    W = 720
    H = 200
    left = 12
    right = 608
    top = 24
    bottom = 170
    if not rows:
        return ""
    lo = min(
        [r[3] for r in rows]
        + [
            trade[k]
            for k in ("entry", "exit", "stop", "target")
            if trade[k] is not None
        ]
    )
    hi = max(
        [r[2] for r in rows]
        + [
            trade[k]
            for k in ("entry", "exit", "stop", "target")
            if trade[k] is not None
        ]
    )
    pad = (hi - lo or 1) * 0.06
    lo -= pad
    hi += pad
    y = lambda p: top + (hi - p) / (hi - lo) * (bottom - top)
    dx = (right - left) / len(rows)
    x = lambda i: left + (i + 0.5) * dx
    el = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" role="img" aria-label="Trade candle evidence"><rect width="{W}" height="{H}" fill="#fff"/>'
    ]
    for k, col in [("stop", "#b4233a"), ("target", "#087c70"), ("entry", "#245f9a")]:
        p = trade[k]
        if p is None:
            continue
        yy = y(p)
        el.append(
            f'<path d="M{left} {yy:.2f}H{right}" stroke="{col}" stroke-dasharray="4 3"/><text x="{right + 4}" y="{yy:.2f}" font-size="10" fill="{col}">{k.upper()} {p:,.2f}</text>'
        )
    for i, (_, o, h, l, c) in enumerate(rows):
        col = "#087c70" if c >= o else "#b4233a"
        xx = x(i)
        bw = max(0.8, min(8, dx * 0.65))
        el.append(
            f'<path d="M{xx:.2f} {y(h):.2f}V{y(l):.2f}" stroke="{col}"/><rect x="{xx - bw / 2:.2f}" y="{min(y(o), y(c)):.2f}" width="{bw:.2f}" height="{max(0.8, abs(y(o) - y(c))):.2f}" fill="{col}"/>'
        )
    for k, col in [("entry", "#245f9a"), ("exit", "#8b5900")]:
        ts = trade[k + "_timestamp"] // chart["display_ms"] * chart["display_ms"]
        idx = next((i for i, r in enumerate(rows) if r[0] == ts), None)
        if idx is not None:
            el.append(
                f'<circle cx="{x(idx):.2f}" cy="{y(trade[k]):.2f}" r="3.6" fill="{col}" stroke="white"/><text x="{x(idx):.2f}" y="{12 if k == "entry" else 185}" text-anchor="middle" font-size="10" fill="{col}">{k.upper()}</text>'
            )
    el.append("</svg>")
    return "".join(el)


def curve_svg(evidence, field):
    series = [
        (evidence.get(k, []), c)
        for k, c in [("original", "#356a9a"), ("selected", "#087c70")]
    ]
    allp = [p for rows, _ in series for p in rows]
    if not allp:
        return ""
    i = 1 if field == "return" else 2
    lo = min(0, min(p[i] for p in allp))
    hi = max(0, max(p[i] for p in allp))
    hi = max(hi, lo + 0.01)
    start = min(p[0] for p in allp)
    end = max(p[0] for p in allp)
    x = lambda t: 52 + 620 * (t - start) / max(1, end - start)
    y = lambda v: 18 + 120 * (hi - v) / (hi - lo)
    el = [
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 700 165" role="img" aria-label="Original and selected holdout curves">'
    ]
    for v in (lo, (lo + hi) / 2, hi):
        el.append(
            f'<path d="M52 {y(v):.2f}H672" stroke="#dbe4ea"/><text x="46" y="{y(v) + 3:.2f}" font-size="10" text-anchor="end" fill="#526477">{v:.1f}%</text>'
        )
    for rows, col in series:
        if rows:
            el.append(
                f'<polyline fill="none" stroke="{col}" stroke-width="1.7" points="'
                + " ".join(f"{x(p[0]):.2f},{y(p[i]):.2f}" for p in rows)
                + '"/>'
            )
    el.append("</svg>")
    return "".join(el)
