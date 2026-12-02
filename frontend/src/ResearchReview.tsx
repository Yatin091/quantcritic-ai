import { useState } from "react";
import { Download, ShieldCheck, CircleAlert, ArrowRight } from "lucide-react";
import {
  fmt,
  pct,
  money,
  date,
  type Research,
  type ResearchTrade,
} from "./api";
const metrics = [
  ["net_return_pct", "Net return", "pct"],
  ["max_drawdown_pct", "Max drawdown", "pct"],
  ["net_profit", "Net P&L", "money"],
  ["profit_factor", "Profit factor", "number"],
  ["win_rate_pct", "Win rate", "pct"],
  ["total_trades", "Closed trades", "int"],
  ["total_fees", "Fees", "money"],
  ["expectancy", "Expectancy / trade", "money"],
  ["average_r", "Average R", "number"],
] as const;
const text = (s: string) => s.replaceAll("_", " ");
function htmlDownload(html: string) {
  const u = URL.createObjectURL(
    new Blob([html], { type: "text/html;charset=utf-8" }),
  );
  const a = document.createElement("a");
  a.href = u;
  a.download = "quantcritic-research-report.html";
  a.click();
  setTimeout(() => URL.revokeObjectURL(u), 1000);
}
function value(v: number | null | undefined, kind: string, delta = false) {
  if (typeof v !== "number" || !Number.isFinite(v)) return "—";
  return kind === "pct"
    ? delta
      ? `${v > 0 ? "+" : ""}${fmt(v)} pp`
      : `${fmt(v)}%`
    : kind === "money"
      ? money(v)
      : fmt(v, kind === "int" ? 0 : 2);
}
function Curves({
  curves,
  field,
}: {
  curves: { original: number[][]; selected: number[][] };
  field: 1 | 2;
}) {
  const all = [...curves.original, ...curves.selected];
  if (!all.length) return null;
  const lo = Math.min(0, ...all.map((p) => p[field])),
    hi = Math.max(0, lo + 0.01, ...all.map((p) => p[field])),
    a = Math.min(...all.map((p) => p[0])),
    b = Math.max(...all.map((p) => p[0]));
  const x = (t: number) => 58 + (612 * (t - a)) / Math.max(1, b - a),
    y = (n: number) => 16 + (132 * (hi - n)) / (hi - lo);
  return (
    <svg
      className="research-curve"
      viewBox="0 0 700 180"
      role="img"
      aria-label={
        field === 1 ? "Holdout cumulative return" : "Holdout drawdown"
      }
    >
      {[lo, (lo + hi) / 2, hi].map((v, i) => (
        <g key={i}>
          <line x1="58" x2="670" y1={y(v)} y2={y(v)} stroke="#29394b" />
          <text
            x="52"
            y={y(v) + 3}
            textAnchor="end"
            fill="#9cafc5"
            fontSize="11"
          >
            {fmt(v, 1)}%
          </text>
        </g>
      ))}
      {(["original", "selected"] as const).map((k, i) => (
        <polyline
          key={k}
          points={curves[k].map((p) => `${x(p[0])},${y(p[field])}`).join(" ")}
          fill="none"
          stroke={i ? "#54d0b1" : "#78aaf6"}
          strokeWidth="2"
        />
      ))}
      <text x="58" y="169" fill="#9cafc5" fontSize="10">
        {date(a).slice(0, 10)}
      </text>
      <text x="670" y="169" textAnchor="end" fill="#9cafc5" fontSize="10">
        {date(b).slice(0, 10)}
      </text>
    </svg>
  );
}
function TradeEvidence({ trade: t }: { trade: ResearchTrade }) {
  const c = t.chart;
  if (!c?.bars.length) return null;
  const rows = c.bars;
  const min = Math.min(
      t.stop,
      t.target ?? t.entry,
      t.entry,
      t.exit,
      ...rows.map((r) => r[3]),
    ),
    max = Math.max(
      t.stop,
      t.target ?? t.entry,
      t.entry,
      t.exit,
      ...rows.map((r) => r[2]),
    );
  const pad = (max - min || 1) * 0.06,
    y = (v: number) => 20 + (138 * (max + pad - v)) / (max - min + 2 * pad),
    dx = 500 / rows.length,
    x = (i: number) => 14 + (i + 0.5) * dx;
  return (
    <div className="research-trade">
      <div className="analyst-finding-head">
        <b>
          {t.direction.toUpperCase()} · {date(t.entry_timestamp)}
        </b>
        <strong className={t.net_pnl > 0 ? "positive-text" : "negative-text"}>
          {money(t.net_pnl)}
        </strong>
      </div>
      <svg
        viewBox="0 0 640 180"
        role="img"
        aria-label="Holdout trade candles, entry and exit"
      >
        {(["stop", "target", "entry"] as const).map((k, i) => {
          const level = t[k];
          return level == null ? null : (
            <g key={k}>
              <line
                x1="14"
                x2="514"
                y1={y(level)}
                y2={y(level)}
                stroke={["#f07586", "#54d0b1", "#78aaf6"][i]}
                strokeDasharray="4 3"
              />
              <text
                x="520"
                y={y(level) + 3}
                fontSize="10"
                fill={["#f07586", "#54d0b1", "#78aaf6"][i]}
              >
                {k.toUpperCase()} {fmt(level)}
              </text>
            </g>
          );
        })}
        {rows.map((r, i) => {
          const col = r[4] >= r[1] ? "#54d0b1" : "#f07586";
          return (
            <g key={r[0]}>
              <line
                x1={x(i)}
                x2={x(i)}
                y1={y(r[2])}
                y2={y(r[3])}
                stroke={col}
              />
              <rect
                x={x(i) - dx * 0.3}
                y={Math.min(y(r[1]), y(r[4]))}
                width={Math.max(0.6, dx * 0.6)}
                height={Math.max(1, Math.abs(y(r[1]) - y(r[4])))}
                fill={col}
              />
            </g>
          );
        })}
        {(["entry", "exit"] as const).map((k, i) => {
          const stamp = k === "entry" ? t.entry_timestamp : t.exit_timestamp;
          const idx = rows.findIndex(
            (r) => r[0] === Math.floor(stamp / c.display_ms) * c.display_ms,
          );
          return idx < 0 ? null : (
            <g key={k}>
              <circle
                cx={x(idx)}
                cy={y(t[k])}
                r="4"
                fill={i ? "#edbb78" : "#78aaf6"}
                stroke="#101722"
              />
              <text
                x={x(idx)}
                y={i ? 176 : 13}
                textAnchor="middle"
                fontSize="10"
                fill={i ? "#edbb78" : "#78aaf6"}
              >
                {k.toUpperCase()}
              </text>
            </g>
          );
        })}
      </svg>
      <small>
        {c.display_ms / 60000}m display · {c.native_ms / 60000}m execution
        {c.partial_edges ? " · Partial edge buckets" : ""} ·{" "}
        {text(t.exit_reason)} · fees {money(t.fees)}
      </small>
      <small>
        Initial SL and final TP shown. Managed exit details remain in exported
        JSON.
      </small>
    </div>
  );
}
export function ResearchReview({
  research: r,
  onExport,
  onRisk,
  onReview,
  busy,
}: {
  research: Research;
  onExport: () => void;
  onRisk: () => void;
  onReview: () => void;
  busy: boolean;
}) {
  const [period, setPeriod] = useState("holdout");
  const [field, setField] = useState<1 | 2>(1);
  const [tradeSide, setTradeSide] = useState("selected");
  const a = r.analyst;
  if (!a) return null;
  const comp = a.comparisons[period] ?? a.comparisons.holdout,
    ret = comp.net_return_pct;
  const selected = r.experiments.find((e) => e.id === r.selection.selected_id);
  const baseline = r.experiments.find((e) => e.id === "original");
  const observations = a.key_observations ?? [];
  const sorted = [...a.findings].sort(
    (x, y) =>
      (({ high: 0, medium: 1, info: 2 })[
        x.severity as "high" | "medium" | "info"
      ] ?? 3) -
      ({ high: 0, medium: 1, info: 2 }[
        y.severity as "high" | "medium" | "info"
      ] ?? 3),
  );
  const grouped = Array.from(new Set(sorted.map((f) => f.code))).map(
    (code) => ({ code, items: sorted.filter((f) => f.code === code) }),
  );
  return (
    <>
      <section className="panel analyst-panel">
        <header className="panel-head">
          <div>
            <p className="eyebrow">RESEARCH ANALYST / EVIDENCE FIRST</p>
            <h2>{baseline?.strategy.name ?? "Quantitative assessment"}</h2>
            <p>
              Completed run · {r.dataset.candles.toLocaleString()} candles ·{" "}
              {r.data_source.toUpperCase()} · {r.dataset.timeframe}
            </p>
          </div>
          <div className="research-actions">
            {r.report.html && (
              <button
                className="secondary"
                onClick={() => htmlDownload(r.report.html!)}
              >
                <Download size={16} /> Download print-ready report
              </button>
            )}
            <button className="secondary" onClick={onExport}>
              <Download size={16} /> JSON
            </button>
          </div>
        </header>
        <div className="analyst-verdict">
          <ShieldCheck size={25} />
          <div>
            <strong>{text(a.verdict)}</strong>
            <p>{a.summary}</p>
            <small>{a.decision_note}</small>
          </div>
        </div>
        <div className="analyst-meta">
          <span>
            Hypotheses: <b>{text(r.proposal_source ?? r.mode)}</b>
          </span>
          <span>
            Walk-forward relative wins:{" "}
            <b>
              {a.walk_forward_relative_wins}/{a.walk_forward_folds}
            </b>
          </span>
          <span>
            Selection:{" "}
            <b>
              {a.selected_is_variant
                ? "Controlled variant"
                : "Original retained"}
            </b>
          </span>
        </div>
        {r.proposal_warning && (
          <p className="notice">
            <CircleAlert size={17} />
            {r.proposal_warning}
          </p>
        )}
        {observations.length > 0 && (
          <div className="research-insights">
            <h3>What the evidence means</h3>
            <ul>
              {observations.map((s, i) => (
                <li key={i}>{s}</li>
              ))}
            </ul>
          </div>
        )}
        <div className="research-actions">
          <button
            className="secondary"
            disabled={busy || !selected}
            onClick={onReview}
          >
            Review selected strategy <ArrowRight size={15} />
          </button>
          <button className="secondary" onClick={onRisk}>
            Risk & robustness <ArrowRight size={15} />
          </button>
        </div>
        <p className="muted tiny">
          Reviewing a variant requires normal approval before a new backtest.
          The original research result remains unchanged.
        </p>
        <h3 className="analyst-subtitle">
          Original vs selected · {period[0].toUpperCase() + period.slice(1)}
        </h3>
        <div
          className="analyst-tabs"
          role="group"
          aria-label="Comparison period"
        >
          {["development", "validation", "holdout"].map((p) => (
            <button
              key={p}
              className={p === period ? "active" : ""}
              aria-pressed={p === period}
              onClick={() => setPeriod(p)}
            >
              {p[0].toUpperCase() + p.slice(1)}
            </button>
          ))}
        </div>
        <div className="analyst-comparison">
          <div>
            <span>Original return</span>
            <strong
              className={
                Number(ret?.original) >= 0 ? "positive-text" : "negative-text"
              }
            >
              {pct(ret?.original)}
            </strong>
          </div>
          <div>
            <span>Selected return</span>
            <strong
              className={
                Number(ret?.selected) >= 0 ? "positive-text" : "negative-text"
              }
            >
              {pct(ret?.selected)}
            </strong>
          </div>
          <div>
            <span>Difference</span>
            <strong>{value(ret?.delta, "pct", true)}</strong>
            <small>Relative change ≠ positive edge</small>
          </div>
        </div>
        <div className="tablewrap">
          <table>
            <thead>
              <tr>
                <th>Metric</th>
                <th>Original</th>
                <th>Selected</th>
                <th>Difference</th>
              </tr>
            </thead>
            <tbody>
              {metrics.map(([key, label, kind]) => (
                <tr key={key}>
                  <td>{label}</td>
                  <td>{value(comp[key]?.original, kind)}</td>
                  <td>{value(comp[key]?.selected, kind)}</td>
                  <td>{value(comp[key]?.delta, kind, true)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {r.final_holdout.curves && (
          <div className="research-curvebox">
            <h3>
              Final holdout equity evidence ·{" "}
              {field === 1 ? "Cumulative return" : "Drawdown"}
            </h3>
            <div className="research-actions">
              <div className="analyst-tabs">
                <button
                  className={field === 1 ? "active" : ""}
                  onClick={() => setField(1)}
                >
                  Cumulative return
                </button>
                <button
                  className={field === 2 ? "active" : ""}
                  onClick={() => setField(2)}
                >
                  Drawdown
                </button>
              </div>
              <small>
                <span style={{ color: "#78aaf6" }}>● Original</span> ·{" "}
                <span style={{ color: "#54d0b1" }}>● Selected</span>
              </small>
            </div>
            <Curves curves={r.final_holdout.curves} field={field} />
            <p className="muted tiny">
              Full mark-to-market equity used for metrics. Chart samples
              preserve local extrema; no extra backtest. Holdout dates may have
              been viewed previously.
            </p>
          </div>
        )}
      </section>
      <section className="panel">
        <header className="panel-head">
          <div>
            <h2>Research findings</h2>
            <p>
              Prioritized observations, with detailed actions available on
              demand.
            </p>
          </div>
        </header>
        {grouped.map(({ code, items }) => (
          <details className="research-finding" key={code}>
            <summary>
              <b>
                {items[0].title} ({items.length})
              </b>
              <small>
                {items[0].severity === "high"
                  ? "Priority review"
                  : text(items[0].severity)}
              </small>
            </summary>
            {items.map((f, i) => (
              <div key={i}>
                <p>{f.detail}</p>
                <p className="analyst-action">{f.action}</p>
              </div>
            ))}
          </details>
        ))}
      </section>
      {r.final_holdout.trade_examples && (
        <section className="panel">
          <header className="panel-head">
            <div>
              <h2>Holdout trade evidence · {text(tradeSide)}</h2>
              <p>
                First chronological profitable and non-profitable trades when
                available; not representative.
              </p>
            </div>
          </header>
          <div className="analyst-tabs">
            {["original", "selected"].map((k) => (
              <button
                key={k}
                className={k === tradeSide ? "active" : ""}
                onClick={() => setTradeSide(k)}
              >
                {text(k)}
              </button>
            ))}
          </div>
          {r.final_holdout.trade_examples[tradeSide]?.length ? (
            <div className="research-trades">
              {r.final_holdout.trade_examples[tradeSide].map((t, i) => (
                <TradeEvidence key={i} trade={t} />
              ))}
            </div>
          ) : (
            <p className="muted">No closed trades in this sample.</p>
          )}
        </section>
      )}
      <section className="panel">
        <details>
          <summary>Research history, methodology and limitations</summary>
          <p>{r.warning}</p>
          <p className="muted">
            Research memory: {text(r.experience?.status ?? "Not available")}.
            Prior holdout results are not used for selection.
          </p>
          {r.experience?.recent?.length ? (
            <div className="tablewrap">
              <table>
                <thead>
                  <tr>
                    <th>Completed UTC</th>
                    <th>Dataset</th>
                    <th>Validation</th>
                    <th>Holdout</th>
                    <th>Verdict</th>
                  </tr>
                </thead>
                <tbody>
                  {r.experience.recent.map((v, i) => (
                    <tr key={i}>
                      <td>{v.created.slice(0, 16)}</td>
                      <td>
                        {v.source} ·{" "}
                        {v.dataset_sha256 === r.dataset.sha256
                          ? "same dataset"
                          : "different dataset"}
                      </td>
                      <td>{pct(v.validation_return_pct)}</td>
                      <td>{pct(v.holdout_return_pct)}</td>
                      <td>{text(v.verdict)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : null}
          <ul>
            {a.limitations.map((x, i) => (
              <li key={i}>{x}</li>
            ))}
          </ul>
        </details>
      </section>
    </>
  );
}
