import type { PositionSizing, SizingSummary } from "./api";
import { fmt, money } from "./api";
const labels: Record<string, string> = {
  capital_limit: "Permitted exposure cap",
  exchange_max_quantity: "Exchange maximum quantity",
  quantity_step: "Exchange quantity rounding",
  exchange_minimum: "Exchange minimum order",
};
export function SizingOverview({
  summary: s,
}: {
  summary?: SizingSummary | null;
}) {
  if (!s) return null;
  return (
    <section className="panel">
      <header className="panel-head">
        <div>
          <h2>Position sizing intelligence</h2>
          <p>
            {s.fixed_initial_rpt_trades
              ? "Starting balance × RPT fixes the planned risk budget for every trade."
              : "Current equity × RPT determines the planned stop risk."}{" "}
            Modeled costs are included.
          </p>
        </div>
      </header>
      <div className="inspect-grid">
        {[
          [
            "Mean requested / implied risk",
            fmt(s.mean_requested_risk_pct, 3) + "%",
          ],
          ["Mean effective risk", fmt(s.mean_effective_risk_pct, 3) + "%"],
          ...(s.research_rpt_trades
            ? []
            : [
                [
                  "Capital-capped trades",
                  `${s.capital_limited_trades} / ${s.trades_with_evidence}`,
                ],
              ]),
          [
            "Mean requested risk used",
            fmt(s.mean_risk_budget_utilization_pct, 2) + "%",
          ],
        ].map(([k, v]) => (
          <div key={k}>
            <small>{k}</small>
            <b>{v}</b>
          </div>
        ))}
      </div>
      {!!s.research_rpt_trades && (
        <p className="muted">
          Theoretical RPT simulation: no buying-power cap, margin or liquidation
          modeling.
        </p>
      )}
      {s.capital_limited_trades > 0 && (
        <p className="muted">
          The allowed exposure cap limited position sizes. Raising account risk
          alone can leave quantity and P&amp;L unchanged. No extra leverage was
          assumed.
        </p>
      )}
    </section>
  );
}
export function SizingDetails({ s }: { s?: PositionSizing }) {
  if (!s) return null;
  return (
    <section>
      <h3>Position sizing · actual execution evidence</h3>
      <div className="inspect-grid">
        {[
          [
            s.sizing_mode === "rpt_initial"
              ? "Starting balance (risk basis)"
              : "Equity at entry",
            money(s.risk_base ?? s.equity),
          ],
          [
            s.sizing_mode === "fixed_quantity"
              ? "Implied risk at requested lot"
              : "Requested risk",
            `${money(s.requested_risk)} (${fmt(s.requested_risk_pct, 3)}%)`,
          ],
          [
            "Modeled initial stop risk",
            `${money(s.planned_risk)} (${fmt(s.effective_risk_pct, 3)}%)`,
          ],
          [
            s.sizing_mode === "fixed_quantity"
              ? "Requested fixed quantity"
              : "Risk-based quantity",
            fmt(s.risk_based_quantity, 8),
          ],
          ...(s.sizing_mode === "rpt_research" ||
          s.sizing_mode === "rpt_initial"
            ? []
            : [
                [
                  "Maximum affordable quantity",
                  fmt(s.capital_limited_quantity, 8),
                ],
              ]),
          ["Executed quantity", fmt(s.executed_quantity, 8)],
          ["Required exposure", fmt(s.required_exposure_multiple, 3) + "x"],
          ...(s.sizing_mode === "rpt_research" ||
          s.sizing_mode === "rpt_initial"
            ? []
            : [
                [
                  "Permitted exposure",
                  fmt(s.permitted_exposure_multiple, 3) + "x",
                ],
              ]),
          ["Actual exposure", fmt(s.actual_exposure_multiple, 3) + "x"],
          ["Entry notional", money(s.entry_notional)],
          ["Cost-adjusted stop risk per unit", money(s.unit_stop_risk)],
          ["Risk budget used", fmt(s.risk_budget_utilization_pct, 2) + "%"],
        ].map(([k, v]) => (
          <div key={k}>
            <small>{k}</small>
            <b>{v}</b>
          </div>
        ))}
      </div>
      <p className="muted">
        {s.limits.length
          ? s.limits.map((k) => labels[k] ?? k).join(" · ")
          : s.sizing_mode === "fixed_quantity"
            ? "Fixed quantity determines size."
            : s.sizing_mode === "rpt_research" ||
                s.sizing_mode === "rpt_initial"
              ? s.sizing_mode === "rpt_initial"
                ? "Fixed starting-balance RPT; theoretical exposure, no margin/liquidation model."
                : "Exact planned RPT; theoretical exposure, no margin/liquidation model."
              : "Risk budget determines quantity."}{" "}
        Gaps and costs can change realized loss.
      </p>
    </section>
  );
}
