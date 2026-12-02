import { ArrowRight, Download } from "lucide-react";
import { fmt, date, type Research, type Strategy } from "./api";
import { comparison, changeSteps, decision } from "./researchSummary";
const display = (v: number | null, unit: string, delta = false) =>
  v === null
    ? "—"
    : `${delta && v > 0 ? "+" : ""}${unit === "$" ? "$" : ""}${fmt(v, unit === "" ? 0 : 2)}${unit === "%" ? (delta ? " pp" : "%") : ""}`;
const reason = (s: string) =>
  (
    ({
      INSUFFICIENT_VALIDATION_TRADES: "Too few trades",
      NO_RELATIVE_RETURN_IMPROVEMENT: "Return did not improve",
      HIGHER_DRAWDOWN: "Drawdown increased",
    }) as Record<string, string>
  )[s] ?? s.replaceAll("_", " ").toLowerCase();
export function TraderResearchSummary({
  research: r,
  onReview,
  onRisk,
  onExport,
  busy,
}: {
  research: Research;
  onReview: (s: Strategy) => void;
  onRisk: () => void;
  onExport: () => void;
  busy: boolean;
}) {
  const rows = comparison(r),
    status = decision(r),
    steps = changeSteps(r),
    selected = r.experiments.find((e) => e.id === r.selection.selected_id),
    original = r.experiments.find((e) => e.id === "original");
  const other = r.experiments.filter((e) => e.hypothesis && !e.selected);
  const base = original?.validation.net_return_pct;
  return (
    <section className="panel trader-research-summary">
      <header className="panel-head">
        <div>
          <p className="eyebrow">YOUR STRATEGY IMPROVEMENT</p>
          <h2>Original vs AI-tested strategy</h2>
          <p>
            {date(r.final_holdout.start_timestamp).slice(0, 10)} –{" "}
            {date(r.dataset.end_ms_exclusive).slice(0, 10)} (UTC, end exclusive)
            · Same final test period and costs
          </p>
        </div>
        <button className="secondary" onClick={onExport}>
          <Download size={15} /> Results
        </button>
      </header>
      <div className={"qc-research-decision " + status.tone}>
        <strong>{status.title}</strong>
        <p>{status.detail}</p>
      </div>
      <div className="tablewrap">
        <table className="qc-research-table">
          <thead>
            <tr>
              <th>Metric</th>
              <th>Original</th>
              <th>
                {r.selection.accepted_variant
                  ? "AI-tested"
                  : "Original retained"}
              </th>
              <th>Difference</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.key}>
                <td>{row.label}</td>
                <td>{display(row.original, row.unit)}</td>
                <td>{display(row.selected, row.unit)}</td>
                <td
                  className={
                    row.favorable === null
                      ? "muted"
                      : row.favorable
                        ? "positive-text"
                        : "negative-text"
                  }
                >
                  {display(row.delta, row.unit, true)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="muted tiny">
        pp = percentage points. Lower drawdown means a smaller historical
        account drop. The last 20% of data was reserved for this comparison; it
        was not used to choose the change in this run.
      </p>
      <div className="qc-research-steps">
        <h3>{steps.length ? "Changes to review" : "No change selected"}</h3>
        {steps.length ? (
          <>
            {steps.map((step, i) => (
              <article key={step.id}>
                <span className="qc-step-number">{i + 1}</span>
                <div>
                  <b>{step.hypothesis?.label ?? "Controlled rule change"}</b>
                  {Object.entries(step.hypothesis?.conditions ?? {}).map(
                    ([k, v]) => (
                      <p key={k}>
                        {k.replaceAll("_", " ")}: {v}
                      </p>
                    ),
                  )}
                  <p className="muted">{step.hypothesis?.rationale}</p>
                  {base != null &&
                    step.validation.total_trades > 0 &&
                    !!original?.validation.total_trades && (
                      <p className="muted tiny">
                        Earlier selection test:{" "}
                        {fmt(step.validation.net_return_pct)}% return (
                        {fmt(step.validation.net_return_pct - base)} pp vs
                        original) · {step.validation.total_trades} trades.
                      </p>
                    )}
                </div>
              </article>
            ))}
            <p className="muted tiny">
              The table measures the complete selected strategy, not the
              separate contribution of each step.
            </p>
            {selected && (
              <button
                className="secondary"
                disabled={busy}
                onClick={() => onReview(selected.strategy)}
              >
                Review changed rules <ArrowRight size={16} />
              </button>
            )}
            <p className="muted tiny">
              Review does not apply the rules. Approve and rerun before using
              them.
            </p>
          </>
        ) : (
          <p>
            The original rules remain unchanged. See rejected experiments below.
          </p>
        )}
      </div>
      {other.length > 0 && (
        <details className="qc-research-details">
          <summary>Other tested ideas ({other.length})</summary>
          <p className="muted tiny">
            Earlier selection period only; these alternatives were not
            separately tested on the final period.
          </p>
          {other.map((e) => (
            <article key={e.id} className="qc-idea">
              <div>
                <b>{e.hypothesis?.label ?? "Rule change"}</b>
                <p>
                  {e.rejection_reasons.length
                    ? e.rejection_reasons.map(reason).join(" · ")
                    : "Passed earlier criteria but not selected"}{" "}
                  · {e.validation.total_trades} trades
                </p>
              </div>
              <div>
                {e.validation.total_trades
                  ? `${fmt(e.validation.net_return_pct)}%`
                  : "No trades"}
                {base != null &&
                  e.validation.total_trades > 0 &&
                  !!original?.validation.total_trades && (
                    <small>
                      {fmt(e.validation.net_return_pct - base)} pp vs original
                    </small>
                  )}
              </div>
            </article>
          ))}
        </details>
      )}
      {r.proposal_warning && (
        <p className="notice">
          AI ranking unavailable; controlled deterministic experiments were
          used.
        </p>
      )}
      <div className="research-actions">
        <button className="secondary" onClick={onRisk}>
          See risk & stability checks <ArrowRight size={15} />
        </button>
        {r.report.html && (
          <button
            className="secondary"
            onClick={() => {
              const url = URL.createObjectURL(
                new Blob([r.report.html!], { type: "text/html;charset=utf-8" }),
              );
              const a = document.createElement("a");
              a.href = url;
              a.download = "quantcritic-research-report.html";
              a.click();
              setTimeout(() => URL.revokeObjectURL(url), 1000);
            }}
          >
            Full report
          </button>
        )}
      </div>
    </section>
  );
}
