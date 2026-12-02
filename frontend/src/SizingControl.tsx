import { money } from "./api";
export { applySizing } from "./sizingConfig";
export function SizingControl({
  rpt,
  onRpt,
  capital,
  disabled,
}: {
  rpt: string;
  onRpt: (v: string) => void;
  capital: number;
  disabled: boolean;
}) {
  const value = Number(rpt),
    valid = Number.isFinite(value) && value > 0 && value <= 100;
  return (
    <section className="rpt-card" aria-labelledby="rpt-title">
      <header className="rpt-head">
        <div>
          <h3 id="rpt-title">Risk per trade</h3>
          <p>Fixed starting-balance sizing</p>
        </div>
        <span className="rpt-basis">No compounding</span>
      </header>
      <div className="rpt-fields">
        <div>
          <label htmlFor="rpt-percent">Risk per trade (RPT)</label>
          <div className="rpt-input">
            <input
              id="rpt-percent"
              aria-invalid={!valid}
              disabled={disabled}
              type="number"
              min="0.01"
              max="100"
              step="any"
              value={rpt}
              onChange={(e) => onRpt(e.target.value)}
            />
            <span>%</span>
          </div>
        </div>
        <div className="rpt-budget" aria-live="polite">
          <small>Risk budget per trade</small>
          <strong>
            {valid && capital > 0 ? money((capital * value) / 100) : "—"}
          </strong>
        </div>
      </div>
      <div
        className="rpt-presets"
        role="group"
        aria-label="Risk percentage presets"
      >
        {["0.5", "1", "2", "3", "5"].map((v) => (
          <button
            key={v}
            type="button"
            disabled={disabled}
            aria-pressed={valid && value === Number(v)}
            onClick={() => onRpt(v)}
          >
            {v}%
          </button>
        ))}
      </div>
      {!valid && (
        <p className="rpt-error">
          Enter a risk percentage greater than 0 and at most 100.
        </p>
      )}
      <div className="rpt-foot">
        <span>Starting balance</span>
        <b>{money(capital)}</b>
      </div>
      <p className="rpt-note">
        Risk stays fixed after wins and losses. Quantity adapts to stop distance
        and modeled costs.
      </p>
      <details className="rpt-disclosure">
        <summary>Simulation assumptions</summary>
        <p>
          Theoretical fractional sizing without buying-power limits. Margin,
          liquidation and funding are not simulated. Gaps can exceed planned
          risk; trading stops when equity is nonpositive.
        </p>
      </details>
    </section>
  );
}
