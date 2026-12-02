import type { InterpretationAudit, Strategy } from "./api";

export function InterpretationReport({
  report,
  strategy,
  stale = false,
}: {
  report?: InterpretationAudit | null;
  strategy?: Strategy | null;
  stale?: boolean;
}) {
  if (!strategy && !report) return null;
  const risk = strategy?.risk as
    | {
        account_risk_percent?: number;
        max_notional_multiple?: number;
        stop_loss?: { type: string; value: number };
        take_profit?: { type: string; value: number };
        exit_management?: unknown;
      }
    | undefined;
  const format = (x?: { type: string; value: number }) =>
    x
      ? `${x.value}${x.type === "percent" ? "%" : x.type === "risk_reward" ? "R" : ` ${x.type.replaceAll("_", " ")}`}`
      : "Not specified";
  return (
    <section
      className="interpretation-review"
      aria-label="Interpretation review"
    >
      <h3>Strategy review</h3>
      {strategy && (
        <dl className="review-grid">
          <div>
            <dt>Market</dt>
            <dd>
              {strategy.market.symbol} · {strategy.market.timeframe}
            </dd>
          </div>
          <div>
            <dt>Direction</dt>
            <dd>{strategy.direction?.toUpperCase() ?? "LONG"}</dd>
          </div>
          <div>
            <dt>Initial stop</dt>
            <dd>{format(risk?.stop_loss)}</dd>
          </div>
          <div>
            <dt>Final target</dt>
            <dd>{format(risk?.take_profit)}</dd>
          </div>
          <div>
            <dt>Position sizing</dt>
            <dd>Configured at test time</dd>
          </div>
        </dl>
      )}
      {stale ? (
        <p className="review-warning">
          The DSL has been edited. Original checks are no longer current;
          approval will recheck the submitted strategy against your prompt.
        </p>
      ) : (
        report && (
          <>
            <p className="review-count">
              {report.matched} explicit requirement checks matched
              {report.mismatched ? ` · ${report.mismatched} mismatches` : ""}
            </p>
            <details>
              <summary>Inspect requirement checks</summary>
              {report.checks.length === 0 ? (
                <p>
                  No explicit requirements matched the deterministic checker.
                </p>
              ) : (
                <div className="review-table">
                  <table>
                    <thead>
                      <tr>
                        <th>Requirement</th>
                        <th>Requested</th>
                        <th>Generated</th>
                        <th>Check</th>
                      </tr>
                    </thead>
                    <tbody>
                      {report.checks.map((c, i) => (
                        <tr key={i}>
                          <td>{c.field}</td>
                          <td>{c.requested}</td>
                          <td>{c.generated}</td>
                          <td
                            className={
                              c.status === "matched"
                                ? "positive-text"
                                : "negative-text"
                            }
                          >
                            {c.status === "matched" ? "Matched" : "Mismatch"}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </details>
            <p className="muted tiny">{report.scope}</p>
          </>
        )
      )}
      <p className="muted tiny">
        Inspect the entry logic, timing and exceptions in the DSL before
        approving. Matching checks are not a strategy accuracy score.
      </p>
    </section>
  );
}
