import { describeCosts } from "./runSettings";
import { type Backtest, type Trade, date, fmt, money, pct } from "./api";
const esc = (v: unknown) =>
  String(v ?? "—").replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ]!,
  );
export function exitLabel(t: Trade) {
  const reason = t.exit_reason.replaceAll("_", " ");
  const partial = t.exit_fills?.some((f) => f.reason === "partial_target");
  return (
    (partial ? "Partial profit + " : "") +
    (t.exit_reason.startsWith("stop")
      ? t.active_stop === t.entry
        ? "breakeven stop"
        : t.stop_history?.at(-1)?.reason === "profit_lock"
          ? "profit-lock " + reason
          : t.stop_history?.at(-1)?.reason === "trailing_stop"
            ? "trailing " + reason
            : reason
      : reason)
  );
}
export function backtestReport(r: Backtest): string {
  const m = r.metrics;
  const values = r.equity.map((x) => x.equity);
  const lo = Math.min(r.initial_capital, ...values),
    hi = Math.max(r.initial_capital, ...values);
  const p = (v: number) => 40 + ((hi - v) / (hi - lo || 1)) * 150;
  const line = values
    .map(
      (v, i) =>
        `${i ? "L" : "M"}${40 + (i / Math.max(1, values.length - 1)) * 670},${p(v)}`,
    )
    .join(" ");
  const color = m.net_profit >= 0 ? "#13815b" : "#b42332";
  const cell = (v: unknown) => `<td>${esc(v)}</td>`;
  const trades = r.trades
    .map(
      (t, i) =>
        `<tr>${cell(i + 1)}${cell(date(t.entry_timestamp))}${cell(date(t.exit_timestamp))}${cell(t.direction)}${cell(fmt(t.entry))}${cell(fmt(t.stop))}${cell(t.target === null ? "No fixed target" : fmt(t.target))}${cell(fmt(t.exit))}${cell(fmt(t.quantity, 6))}${cell(exitLabel(t))}${cell(money(t.fees))}<td class="${t.net_pnl < 0 ? "loss" : "gain"}">${esc(money(t.net_pnl))}</td></tr>`,
    )
    .join("");
  const fixedBase =
    (r.run_request?.strategy.risk as Record<string, unknown> | undefined)
      ?.sizing_policy === "rpt_initial" ||
    r.trades.some((t) => t.position_sizing?.sizing_mode === "rpt_initial");
  const researchRPT =
    fixedBase ||
    (r.run_request?.strategy.risk as Record<string, unknown> | undefined)
      ?.sizing_policy === "rpt_research" ||
    r.trades.some((t) => t.position_sizing?.sizing_mode === "rpt_research");
  const sizing = r.trades
    .flatMap((t, i) => {
      const s = t.position_sizing;
      return s
        ? [
            `<tr>${cell(i + 1)}${cell(money(s.risk_base ?? s.equity))}${cell(money(s.requested_risk))}${cell(fmt(s.requested_risk_pct, 3) + "%")}${cell(money(s.planned_risk))}${cell(fmt(s.effective_risk_pct, 3) + "%")}${cell(fmt(s.risk_based_quantity, 8))}${researchRPT ? "" : cell(fmt(s.capital_limited_quantity, 8))}${cell(fmt(s.executed_quantity, 8))}${cell(s.limits.join(", ") || (s.sizing_mode === "rpt_research" || s.sizing_mode === "rpt_initial" ? "theoretical RPT; no margin/liquidation model" : s.sizing_mode === "fixed_quantity" ? "fixed quantity" : "risk budget"))}</tr>`,
          ]
        : [];
    })
    .join("");
  const legs = r.trades
    .flatMap((t, i) =>
      (t.exit_fills ?? []).map(
        (f) =>
          `<tr>${cell(i + 1)}${cell(date(f.timestamp))}${cell(f.reason)}${cell(fmt(f.price))}${cell(fmt(f.quantity, 6))}${cell(money(f.net_pnl))}</tr>`,
      ),
    )
    .join("");
  const stopChanges = r.trades
    .flatMap((t, i) =>
      (t.stop_history ?? []).map(
        (s) =>
          `<tr>${cell(i + 1)}${cell(date(s.effective_timestamp))}${cell(s.reason)}${cell(fmt(s.previous_stop))}${cell(fmt(s.stop))}${cell(t.entry !== t.stop ? fmt(((t.direction === "long" ? 1 : -1) * (s.stop - t.entry)) / Math.abs(t.entry - t.stop)) + "R" : "—")}${cell(s.trigger_r != null ? `${s.trigger_r}R ${s.trigger_mode ?? ""} @ ${fmt(s.trigger_price)}` : s.basis_price != null ? `${s.trail_basis ?? ""} @ ${fmt(s.basis_price)}; distance ${fmt(s.distance)}` : "—")}</tr>`,
      ),
    )
    .join("");
  return `<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>QuantCritic AI | Historical test</title><style>body{font:14px system-ui,sans-serif;color:#162b3b;max-width:1200px;margin:32px auto;padding:0 24px}h1{font-size:28px}h2{font-size:19px;margin-top:28px}p{line-height:1.6}header{border-bottom:3px solid #17665c;padding-bottom:15px}.metrics{display:grid;grid-template-columns:repeat(3,1fr);gap:12px}.metric{border:1px solid #c9d3db;padding:12px;border-radius:6px}.metric b{display:block;font-size:23px;margin-top:7px}table{border-collapse:collapse;width:100%;font-size:11px}th,td{padding:7px;border-bottom:1px solid #dce2e7;text-align:left}th{background:#eaf0f4}.gain{color:#13815b}.loss{color:#b42332}pre{white-space:pre-wrap;overflow-wrap:anywhere;font-size:10px}.hash{overflow-wrap:anywhere}svg{width:100%;max-height:240px}@page{size:A4 landscape;margin:12mm}@media print{body{margin:0;max-width:none;padding:0}button{display:none}thead{display:table-header-group}tr,.metrics,svg{break-inside:avoid}h2{break-after:avoid}th,td{font-size:8px;padding:4px}*{print-color-adjust:exact;-webkit-print-color-adjust:exact}} </style><header><small>QUANTCRITIC AI / BACKTEST REPORT</small><h1>${esc(r.strategy)}</h1><p>${esc(r.data_source)} · ${esc(r.dataset.timeframe)} · ${esc(date(r.dataset.start_ms))} to ${esc(date(r.dataset.end_ms_exclusive))} (exclusive) · ${esc(r.dataset.candles)} candles · Engine ${esc(r.engine_version ?? "legacy")}</p><button onclick="window.print()">Print / Save PDF</button></header><h2>Historical outcome</h2><div class="metrics">${[
    ["Net return", pct(m.net_return_pct)],
    ["Net P&L", money(m.net_profit)],
    ["Max drawdown", fmt(m.max_drawdown_pct) + "%"],
    ["Closed trades", m.total_trades],
    ["Win rate", m.win_rate_pct === null ? "—" : fmt(m.win_rate_pct) + "%"],
    ["Recorded fees", money(m.total_fees)],
  ]
    .map(([k, v]) => `<div class="metric">${esc(k)}<b>${esc(v)}</b></div>`)
    .join(
      "",
    )}</div><p>Starting balance ${esc(money(r.initial_capital))} · Ending balance ${esc(money(r.final_capital))}. Simulation only; modeled fees/slippage, no futures funding. Historical results are not forecasts. ${esc(describeCosts(r.run_request?.settings))}${researchRPT ? " Theoretical RPT model: no exposure cap or margin/liquidation simulation." : ""}</p><h2>Account value</h2><svg viewBox="0 0 740 220" role="img" aria-label="Account value"><line x1="40" y1="${p(r.initial_capital)}" x2="710" y2="${p(r.initial_capital)}" stroke="#7c8995" stroke-dasharray="4 4"/><path d="${line}" stroke="${color}" stroke-width="2" fill="none"/><text x="40" y="22" font-size="12">${esc(money(hi))}</text><text x="40" y="210" font-size="12">${esc(money(lo))}</text></svg><h2>Observed limitations</h2>${r.diagnostics.map((d) => `<p><strong>${esc(d.code)}</strong> — ${esc(d.detail)}</p>`).join("") || "<p>No configured alerts.</p>"}<h2>Complete trade history (${r.trades.length} trades)</h2><table><thead><tr>${["#", "Entry UTC", "Exit bar UTC", "Side", "Entry", "Initial SL", "Final TP", "Last fill", "Quantity", "Exit description", "Fees", "Net P&L"].map((h) => `<th>${h}</th>`).join("")}</tr></thead><tbody>${trades}</tbody></table>${sizing ? `<h2>Position sizing evidence</h2><p>${researchRPT ? (fixedBase ? "RPT uses fixed starting balance × RPT, divided by modeled stop risk per unit." : "RPT uses current equity × RPT, divided by modeled stop risk per unit.") + "  Fractional quantities; no buying-power, margin, liquidation or funding model. Results may not be executable with the stated equity." : "Legacy sizing respects the recorded exposure and quantity constraints."} Modeled stop risk includes costs and does not guarantee realized loss.</p><table><thead><tr><th>Trade</th><th>${fixedBase ? "Starting balance (risk basis)" : "Equity"}</th><th>Requested / implied risk</th><th>Requested / implied %</th><th>Planned risk</th><th>Effective %</th><th>Requested qty</th>${researchRPT ? "" : "<th>Capital qty</th>"}<th>Executed qty</th><th>Limits</th></tr></thead><tbody>${sizing}</tbody></table>` : ""}${legs ? `<h2>Execution legs</h2><table><thead><tr><th>Trade</th><th>Bar UTC</th><th>Reason</th><th>Fill</th><th>Quantity</th><th>Net P&L</th></tr></thead><tbody>${legs}</tbody></table>` : ""}${stopChanges ? `<h2>Protective stop history</h2><table><thead><tr><th>Trade</th><th>Effective UTC</th><th>Reason</th><th>Previous SL</th><th>Active SL</th><th>Locked price R</th><th>Trigger / basis</th></tr></thead><tbody>${stopChanges}</tbody></table>` : ""}<h2>Reproducibility</h2><p class="hash">Dataset SHA-256: ${esc(r.dataset.sha256)}</p><p>Intrabar fills are modeled; timestamps identify execution bars, not observed tick times. No-fixed-target positions may still have partial profit targets.</p>${r.run_request ? `<pre>${esc(JSON.stringify(r.run_request, null, 2))}</pre>` : "<p>Exact request unavailable in this older export.</p>"}</html>`;
}
export function saveBacktestReport(r: Backtest) {
  const url = URL.createObjectURL(
    new Blob([backtestReport(r)], { type: "text/html;charset=utf-8" }),
  );
  const a = document.createElement("a");
  a.href = url;
  a.download = "quantcritic-backtest-report.html";
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
