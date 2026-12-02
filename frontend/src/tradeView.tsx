import { useMemo, useState } from "react";
import type { Backtest, Trade } from "./api";
import { date, fmt, money } from "./api";
import { CandleChart } from "./charts";
import { SizingDetails } from "./PositionSizing";
import { tradeOverlay } from "./tradeAnnotations";
import { snapshotSVG } from "./tradeGraphic";
import {
  tradeRows,
  resample,
  defaultFrame,
  displayFrames,
  supported,
  partialEdges,
} from "./tradeTimeframe";
function saveSVG(svg: string, index: number, tf: string) {
  const url = URL.createObjectURL(new Blob([svg], { type: "image/svg+xml" }));
  const a = document.createElement("a");
  a.href = url;
  a.download = `quantcritic-trade-${index + 1}-${tf}.svg`;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
export function TradeSnapshot({
  result,
  trade,
  index,
}: {
  result: Backtest;
  trade: Trade;
  index: number;
}) {
  const { svg, tf } = useMemo(() => {
    const base = result.dataset.timeframe,
      rows = tradeRows(result, index),
      tf = rows.length <= 6000 ? base : defaultFrame(rows, base),
      bars = resample(rows, base, tf);
    return {
      tf,
      svg:
        bars.length && bars.length <= 6000
          ? snapshotSVG(
              [bars],
              trade,
              tf,
              index,
              base,
              partialEdges(rows, base, tf),
              tradeOverlay(result, trade, bars, tf, index),
            )
          : "",
    };
  }, [result, trade, index]);
  return svg ? (
    <img
      className="trade-thumb"
      loading="lazy"
      alt={`Trade ${index + 1} · ${tf} continuous candle chart`}
      src={"data:image/svg+xml;charset=utf-8," + encodeURIComponent(svg)}
    />
  ) : (
    <span className="muted">
      {result.trade_evidence?.continuous
        ? "Open full interactive chart"
        : "Rerun for continuous chart"}
    </span>
  );
}
export function TradeInspector({
  result,
  trade,
  index,
  onClose,
}: {
  result: Backtest;
  trade: Trade;
  index: number;
  onClose: () => void;
}) {
  const base = result.dataset.timeframe;
  const rows = useMemo(() => tradeRows(result, index), [result, index]);
  const [tf, setTf] = useState(() =>
    rows.length <= 6000 ? base : defaultFrame(rows, base),
  );
  const bars = useMemo(() => resample(rows, base, tf), [rows, base, tf]);
  const partial = partialEdges(rows, base, tf);
  const overlay = useMemo(
    () => tradeOverlay(result, trade, bars, tf, index),
    [result, trade, bars, tf, index],
  );
  const distance = Math.abs(trade.entry - trade.stop);
  return (
    <div className="trade-inspector" id="trade-inspector">
      <div className="inspect-header">
        <div>
          <h3>
            Trade #{index + 1} · {trade.direction.toUpperCase()}
          </h3>
          <p className="muted">
            {date(trade.entry_timestamp)} → {date(trade.exit_timestamp)} ·{" "}
            {trade.exit_reason.replaceAll("_", " ")}
          </p>
        </div>
        <div className="inline-actions">
          <button
            className="secondary"
            disabled={!bars.length}
            onClick={() =>
              saveSVG(
                snapshotSVG([bars], trade, tf, index, base, partial, overlay),
                index,
                tf,
              )
            }
          >
            Save {tf} chart SVG
          </button>
          <button className="secondary" onClick={onClose}>
            Close
          </button>
        </div>
      </div>
      <div className="inspect-grid">
        {[
          ["Entry", fmt(trade.entry)],
          ["Initial stop loss", fmt(trade.stop)],
          ["Take profit", fmt(trade.target)],
          ["Exit fill", fmt(trade.exit)],
          ["Quantity", fmt(trade.quantity, 6)],
          ["Planned risk", money(trade.planned_risk)],
          ["Fees", money(trade.fees)],
          ["Net P&L", money(trade.net_pnl)],
          ["Realized R", fmt(trade.r_multiple) + "R"],
          ...(trade.exit_fills
            ? [["Final active SL", fmt(trade.active_stop)]]
            : []),
        ].map(([label, value]) => (
          <div key={label}>
            <small>{label}</small>
            <b>{value}</b>
          </div>
        ))}
      </div>
      {rows.length > 0 ? (
        <>
          <div className="trade-timeframes">
            <div
              className="inline-actions"
              role="group"
              aria-label="Trade chart timeframe"
            >
              {displayFrames(base).map((t) => (
                <button
                  key={t}
                  type="button"
                  className={
                    "secondary " + (tf === t ? "timeframe-active" : "")
                  }
                  aria-pressed={tf === t}
                  disabled={!supported(base, t)}
                  title={
                    supported(base, t)
                      ? `View ${t} candles`
                      : `Unavailable: original dataset is ${base}`
                  }
                  onClick={() => setTf(t)}
                >
                  {t.toUpperCase()}
                </button>
              ))}
            </div>
            <small className="muted">
              {bars.length.toLocaleString()} candles · entire trade ·{" "}
              {tf === base ? "original OHLC" : "UTC-aligned OHLC aggregation"}
            </small>
          </div>
          <CandleChart
            result={result}
            focus={trade}
            nativeRows={bars}
            displayTimeframe={tf}
            overlay={overlay}
          />
          {tf !== base ? (
            <p className="muted tiny">
              Switch to the original {base} timeframe for exact strategy
              drawings.
            </p>
          ) : overlay.marks.length || overlay.lines.length ? (
            <>
              <section className="compact-trade-evidence">
                <h3>Trade setup</h3>
                {overlay.lines.length > 0 && (
                  <div className="evidence-tags">
                    {overlay.lines.map((a) => (
                      <span key={a.label} style={{ color: a.color }}>
                        {a.label}
                      </span>
                    ))}
                  </div>
                )}
                {overlay.marks.map((a, i) => (
                  <div className="evidence-row" key={i}>
                    <b>{a.label}</b>
                    <span>{fmt(a.price)}</span>
                    <small>{date(a.timestamp)}</small>
                  </div>
                ))}
              </section>
            </>
          ) : (
            <p className="muted tiny">
              No recorded strategy drawings for this trade. Raw execution
              evidence remains available below.
            </p>
          )}
          {partial && (
            <p className="muted tiny">
              The dataset starts or ends inside a display bucket; edge candle
              may be partial.
            </p>
          )}
        </>
      ) : (
        <p className="notice">
          This report lacks continuous trade evidence. Run a new backtest to
          inspect the complete trade.
        </p>
      )}
      {trade.exit_fills && (
        <>
          <details className="trade-audit-details">
            <summary>
              Execution audit · {trade.exit_fills.length} fill(s)
            </summary>
            <div style={{ overflowX: "auto" }}>
              <table>
                <thead>
                  <tr>
                    <th>Execution bar (UTC)</th>
                    <th>Reason</th>
                    <th>Fill price</th>
                    <th>Quantity</th>
                    <th>Fees</th>
                    <th>Net P&L</th>
                  </tr>
                </thead>
                <tbody>
                  {trade.exit_fills.map((a, i) => (
                    <tr key={i}>
                      <td>{date(a.timestamp)}</td>
                      <td>{a.reason.replaceAll("_", " ")}</td>
                      <td>{fmt(a.price)}</td>
                      <td>{fmt(a.quantity, 6)}</td>
                      <td>{money(a.fees)}</td>
                      <td>{money(a.net_pnl)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </details>
          <h3>Protective stop</h3>
          <div className="stop-dashboard">
            <div>
              <small>STOP ADJUSTMENTS</small>
              <b>{Math.max(0, (trade.stop_history?.length ?? 1) - 1)}</b>
            </div>
            <div>
              <small>LAST ACTIVE STOP</small>
              <b>{fmt(trade.active_stop ?? trade.stop)}</b>
            </div>
            <div>
              <small>FINAL LOCKED PRICE R</small>
              <b>
                {distance > 0
                  ? fmt(
                      ((trade.direction === "long" ? 1 : -1) *
                        ((trade.active_stop ?? trade.stop) - trade.entry)) /
                        distance,
                    ) + "R"
                  : "—"}
              </b>
            </div>
            <div>
              <small>LAST STOP RULE</small>
              <b>
                {trade.stop_history?.at(-1)?.reason.replaceAll("_", " ") ??
                  "initial stop"}
              </b>
            </div>
          </div>
          <details className="trade-audit-details">
            <summary>
              Stop history · {trade.stop_history?.length ?? 0} events
            </summary>
            <p className="muted tiny">
              Stop changes apply next bar; realized profit can differ due to
              gaps and costs.
            </p>
            <div style={{ overflowX: "auto" }}>
              <table>
                <thead>
                  <tr>
                    <th>Effective bar (UTC)</th>
                    <th>Reason</th>
                    <th>Previous SL</th>
                    <th>Active SL</th>
                    <th>Locked price R</th>
                    <th>Trigger / reference</th>
                  </tr>
                </thead>
                <tbody>
                  {trade.stop_history?.map((a, i) => (
                    <tr key={i}>
                      <td>{date(a.effective_timestamp)}</td>
                      <td>{a.reason.replaceAll("_", " ")}</td>
                      <td>{fmt(a.previous_stop)}</td>
                      <td>{fmt(a.stop)}</td>
                      <td>
                        {distance > 0
                          ? fmt(
                              ((trade.direction === "long" ? 1 : -1) *
                                (a.stop - trade.entry)) /
                                distance,
                            ) + "R"
                          : "—"}
                      </td>
                      <td>
                        {a.trigger_r != null
                          ? `${a.trigger_r}R ${a.trigger_mode ?? ""}`
                          : a.basis_price != null
                            ? `${a.trail_basis ?? ""} ${fmt(a.basis_price)} −/+ ${fmt(a.distance)}`
                            : a.trigger_price != null
                              ? fmt(a.trigger_price)
                              : "—"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </details>
        </>
      )}
      <details className="trade-audit-details">
        <summary>Position sizing &amp; technical evidence</summary>
        <SizingDetails s={trade.position_sizing} />
        <p className="muted tiny">
          Recorded execution evidence, not independent validation. Original
          timeframe: {base}.
        </p>
        {overlay.marks.map((a, i) => (
          <p className="muted tiny" key={i}>
            {a.label}: {a.detail}
          </p>
        ))}
        <details>
          <summary>Raw values</summary>
          <pre className="jsonview">{JSON.stringify(trade, null, 2)}</pre>
        </details>
      </details>
    </div>
  );
}
