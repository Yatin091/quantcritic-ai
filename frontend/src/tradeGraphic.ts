import type { TradeOverlay } from "./tradeAnnotations";
import type { Trade, Candle } from "./api";
import { date, fmt, money } from "./api";
import { bucket } from "./tradeTimeframe";
const changesLegend = (t: Trade) =>
  t.stop_history?.length ? " Gold: active SL · Purple: partial exit." : "";
const esc = (s: string) =>
  s
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
export function snapshotSVG(
  windows: Candle[][],
  trade: Trade,
  timeframe: string,
  index: number,
  base = timeframe,
  partial = false,
  overlay?: TradeOverlay,
) {
  const W = 760,
    visibleOverlay = timeframe === base ? overlay : undefined,
    H =
      300 +
      (visibleOverlay
        ? 18 * (visibleOverlay.lines.length + visibleOverlay.marks.length)
        : 0),
    all = windows.flat();
  if (!all.length) return "";
  const out: string[] = [
    `<svg xmlns="http://www.w3.org/2000/svg" width="${W}" height="${H}" viewBox="0 0 ${W} ${H}"><rect width="${W}" height="${H}" rx="10" fill="#101722"/><g font-family="Arial,sans-serif"><text x="16" y="21" fill="#d8e5f1" font-size="13" font-weight="bold">TRADE #${index + 1} · ${esc(trade.direction.toUpperCase())} · ${esc(timeframe)} · ${esc(money(trade.net_pnl))} net</text>`,
  ];
  const gap = 12,
    panelW = (W - 32 - gap * (windows.length - 1)) / windows.length;
  windows.forEach((rows, panel) => {
    if (!rows.length) return;
    const x0 = 16 + panel * (panelW + gap),
      plotW = panelW - 73,
      top = 48,
      bottom = 242;
    let high = Math.max(
        trade.stop,
        trade.target ?? trade.entry,
        trade.entry,
        trade.exit,
      ),
      low = Math.min(
        trade.stop,
        trade.target ?? trade.entry,
        trade.entry,
        trade.exit,
      );
    for (const c of rows) {
      high = Math.max(high, c.high);
      low = Math.min(low, c.low);
    }
    for (const a of trade.stop_history ?? []) {
      high = Math.max(high, a.stop);
      low = Math.min(low, a.stop);
    }
    for (const a of trade.exit_fills ?? []) {
      high = Math.max(high, a.price);
      low = Math.min(low, a.price);
    }
    if (overlay && timeframe === base) {
      for (const trace of overlay.lines)
        for (const pt of trace.points) {
          high = Math.max(high, pt.value);
          low = Math.min(low, pt.value);
        }
      for (const a of overlay.marks) {
        high = Math.max(high, a.high ?? a.price);
        low = Math.min(low, a.low ?? a.price);
      }
    }
    const pad = (high - low || 1) * 0.07;
    const y = (p: number) =>
        top + ((high + pad - p) / (high - low + 2 * pad)) * (bottom - top),
      dx = plotW / rows.length,
      x = (i: number) => x0 + (i + 0.5) * dx;
    out.push(
      `<text x="${x0}" y="39" font-size="10" fill="#93a5ba">${windows.length > 1 ? (panel === 0 ? "ENTRY WINDOW" : "EXIT WINDOW") : timeframe === base ? "ORIGINAL EXECUTION CANDLES" : "UTC-ALIGNED DISPLAY CANDLES"}</text>`,
    );
    for (let i = 0; i < 4; i++) {
      let yy = top + ((bottom - top) * i) / 3;
      out.push(`<path d="M${x0} ${yy}H${x0 + plotW}" stroke="#263446"/>`);
    }
    for (const [p, label, color] of [
      [trade.stop, "Initial SL", "#f07586"],
      [trade.target, "TP", "#35c9a0"],
      [trade.entry, "IN", "#67a9ff"],
    ] as const) {
      if (p == null) continue;
      let yy = y(p);
      out.push(
        `<path d="M${x0} ${yy}H${x0 + plotW}" stroke="${color}" stroke-dasharray="4 3" opacity=".85"/><text x="${x0 + plotW + 3}" y="${yy + 3}" font-size="9" fill="${color}">${label} ${esc(fmt(p, 2))}</text>`,
      );
    }
    if (overlay && timeframe === base) {
      const first = rows[0].timestamp,
        last = rows.at(-1)!.timestamp;
      for (const a of overlay.marks) {
        if (a.start == null || a.end == null || a.end < first || a.start > last)
          continue;
        const start = rows.findIndex((c) => c.timestamp >= a.start!),
          end =
            rows.length -
            1 -
            [...rows].reverse().findIndex((c) => c.timestamp <= a.end!);
        if (start < 0 || end < start) continue;
        const l = x(start) - dx / 2,
          r = x(end) + dx / 2;
        if (a.kind === "zone" && a.low != null && a.high != null)
          out.push(
            `<rect x="${l}" y="${y(a.high)}" width="${r - l}" height="${Math.max(1, y(a.low) - y(a.high))}" fill="${a.label.includes("ORDER BLOCK") ? "#d9a95d" : "#58c6d5"}" fill-opacity=".19" stroke="${a.label.includes("ORDER BLOCK") ? "#d9a95d" : "#58c6d5"}" stroke-width=".7"/>`,
          );
        else if (a.kind === "level")
          out.push(
            `<path d="M${l} ${y(a.price)}H${r}" stroke="#bca7ff" stroke-dasharray="3 3"/>`,
          );
      }
    }
    rows.forEach((c, i) => {
      const col = c.close >= c.open ? "#35c9a0" : "#f07586",
        xx = x(i),
        body = Math.max(1, Math.abs(y(c.open) - y(c.close))),
        bw = Math.max(1, Math.min(11, dx * 0.67));
      out.push(
        `<path d="M${xx} ${y(c.high)}V${y(c.low)}" stroke="${col}"/><rect x="${xx - bw / 2}" y="${Math.min(y(c.open), y(c.close))}" width="${bw}" height="${body}" fill="${col}"/>`,
      );
    });
    if (overlay && timeframe === base) {
      const byTime = new Map(rows.map((c, i) => [c.timestamp, i]));
      for (const trace of overlay.lines) {
        const points = trace.points.filter((p) => byTime.has(p.timestamp));
        if (points.length)
          out.push(
            `<path d="${points.map((p, i) => `${i ? "L" : "M"}${x(byTime.get(p.timestamp)!)} ${y(p.value)}`).join(" ")}" stroke="${trace.color}" stroke-width="1.2" fill="none"/>`,
          );
      }
      overlay.marks.forEach((a, j) => {
        const i = byTime.get(a.timestamp);
        if (i == null) return;
        const xx = x(i),
          yy = y(a.price);
        out.push(
          `<circle cx="${xx}" cy="${yy}" r="6" fill="#101722" stroke="#bca7ff"/><text x="${xx}" y="${yy + 3}" font-size="8" fill="#eee5ff" text-anchor="middle">${j + 1}</text>`,
        );
      });
    }
    // Draw the stop path only over the trade's active display bars. Multiple changes inside a coarse candle are shown at their bucket; exact sequence is in the audit table.
    const changes = trade.stop_history ?? [];
    if (changes.length) {
      let path = "";
      let prior: number | undefined;
      let changeIndex = 0;
      const first = bucket(trade.entry_timestamp, timeframe),
        last = bucket(trade.exit_timestamp, timeframe);
      rows.forEach((c, i) => {
        if (c.timestamp < first || c.timestamp > last) return;
        while (
          changeIndex + 1 < changes.length &&
          bucket(changes[changeIndex + 1].effective_timestamp, timeframe) <=
            c.timestamp
        )
          changeIndex++;
        const stop = changes[changeIndex].stop;
        path +=
          prior === undefined ? `M${x(i)} ${y(stop)}` : `H${x(i)}V${y(stop)}`;
        prior = stop;
      });
      out.push(
        `<path d="${path}" fill="none" stroke="#eab308" stroke-width="1.8"/>`,
      );
    }
    for (const a of trade.exit_fills ?? []) {
      if (a.reason !== "partial_target") continue;
      const i = rows.findIndex(
        (c) => c.timestamp === bucket(a.timestamp, timeframe),
      );
      if (i >= 0)
        out.push(
          `<circle cx="${x(i)}" cy="${y(a.price)}" r="4" fill="#c4a5ff" stroke="#101722"/>`,
        );
    }
    for (const [stamp, price, label, color] of [
      [trade.entry_timestamp, trade.entry, "IN", "#67a9ff"],
      [trade.exit_timestamp, trade.exit, "OUT", "#f7d27b"],
    ] as const) {
      const i = rows.findIndex((c) => c.timestamp === bucket(stamp, timeframe));
      if (i >= 0) {
        const xx = x(i),
          yy = y(price);
        const ly = Math.min(
          bottom - 4,
          Math.max(top + 12, yy + (label === "IN" ? 18 : -10)),
        );
        out.push(
          `<circle cx="${xx}" cy="${yy}" r="4" fill="${color}" stroke="#101722"/><rect x="${xx - 13}" y="${ly - 10}" width="26" height="13" rx="3" fill="#101722" stroke="${color}" stroke-width=".6"/><text x="${xx}" y="${ly}" font-size="9" font-weight="bold" text-anchor="middle" fill="${color}">${label}</text>`,
        );
      }
    }
    out.push(
      `<text x="${x0}" y="257" font-size="9" fill="#93a5ba">${esc(date(rows[0].timestamp).slice(5, 16))}</text><text x="${x0 + plotW}" y="257" text-anchor="end" font-size="9" fill="#93a5ba">${esc(date(rows.at(-1)!.timestamp).slice(5, 16))}</text>`,
    );
  });
  out.push(
    `<text x="16" y="284" font-size="10" fill="#93a5ba">UTC · ${windows.length > 1 ? "Separate entry / exit windows; middle omitted." : timeframe === base ? "Original OHLC, exact simulated fills." : "Aggregated OHLC; exact simulated fills." + (partial ? " Edge bucket partial." : "")} Markers identify display bars; fills retain original prices.${changesLegend(trade)}</text>`,
  );
  if (visibleOverlay) {
    let yy = 302;
    for (const line of visibleOverlay.lines) {
      out.push(
        `<text x="16" y="${yy}" font-size="10" fill="${line.color}">${esc(line.label)} · confirmed feature values</text>`,
      );
      yy += 18;
    }
    visibleOverlay.marks.forEach((a, i) => {
      out.push(
        `<text x="16" y="${yy}" font-size="10" fill="#bca7ff">${i + 1}. ${esc(a.label)} · ${esc(date(a.timestamp))} · ${esc(fmt(a.price))}</text>`,
      );
      yy += 18;
    });
  }
  out.push(`</g></svg>`);
  return out.join("");
}
