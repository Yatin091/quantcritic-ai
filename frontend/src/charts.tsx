import type { TradeOverlay } from "./tradeAnnotations";
import { useEffect, useRef } from "react";
import {
  createChart,
  ColorType,
  type UTCTimestamp,
  type SeriesMarker,
} from "lightweight-charts";
import type { Backtest, Trade } from "./api";
import { fmt, date, money } from "./api";
import { bucket } from "./tradeTimeframe";
export function CandleChart({
  result,
  focus,
  nativeRows,
  displayTimeframe,
  overlay,
}: {
  result: Backtest;
  focus: Trade | null;
  nativeRows?: Backtest["chart"]["candles"];
  displayTimeframe?: string;
  overlay?: TradeOverlay;
}) {
  const tf = displayTimeframe ?? result.dataset.timeframe;
  const el = useRef<HTMLDivElement>(null);
  const rows =
    nativeRows ??
    result.chart.native_tail ??
    (result.chart.stride === 1 ? result.chart.candles : []);
  useEffect(() => {
    if (!el.current || !rows.length) return;
    const node = el.current;
    const chart = createChart(node, {
      width: node.clientWidth,
      height: focus ? 390 : 340,
      layout: {
        background: { type: ColorType.Solid, color: "#101722" },
        textColor: "#93a5ba",
      },
      grid: {
        vertLines: { color: "#1c2938" },
        horzLines: { color: "#1c2938" },
      },
      rightPriceScale: { borderColor: "#263446" },
      timeScale: {
        borderColor: "#263446",
        timeVisible: true,
        secondsVisible: false,
      },
      crosshair: { mode: 0 },
    });
    const series = chart.addCandlestickSeries({
      upColor: "#35c9a0",
      downColor: "#f07586",
      borderVisible: false,
      wickUpColor: "#35c9a0",
      wickDownColor: "#f07586",
    });
    series.setData(
      rows.map((c) => ({
        time: (c.timestamp / 1000) as UTCTimestamp,
        open: c.open,
        high: c.high,
        low: c.low,
        close: c.close,
      })),
    );
    if (focus) {
      const markers: SeriesMarker<UTCTimestamp>[] = [];
      for (const [stamp, label, color, position, shape] of [
        [
          focus.entry_timestamp,
          "ENTRY",
          "#67a9ff",
          focus.direction === "long" ? "belowBar" : "aboveBar",
          focus.direction === "long" ? "arrowUp" : "arrowDown",
        ],
        [focus.exit_timestamp, "EXIT", "#f7d27b", "inBar", "circle"],
      ] as const) {
        if (rows.some((c) => c.timestamp === bucket(stamp, tf)))
          markers.push({
            time: (bucket(stamp, tf) / 1000) as UTCTimestamp,
            position,
            shape,
            color,
            text: label,
          });
      }
      for (const [i, a] of (overlay?.marks ?? []).entries())
        if (rows.some((c) => c.timestamp === a.timestamp))
          markers.push({
            time: (a.timestamp / 1000) as UTCTimestamp,
            position: "aboveBar",
            shape: "circle",
            color: "#bca7ff",
            text: String(i + 1),
          });
      series.setMarkers(
        markers.sort((a, b) => Number(a.time) - Number(b.time)),
      );
      for (const [price, title, color] of [
        [focus.entry, "Entry", "#67a9ff"],
        [focus.stop, "Initial SL", "#f07586"],
        [focus.target, "TP", "#35c9a0"],
        [focus.exit, "Exit fill", "#f7d27b"],
      ] as const)
        if (price != null)
          series.createPriceLine({
            price,
            title,
            color,
            lineWidth: 1,
            lineStyle: 2,
            axisLabelVisible: true,
          });
    }
    if (focus?.stop_history?.length) {
      const changes = focus.stop_history;
      const active = rows.filter(
        (c) =>
          c.timestamp >= bucket(focus.entry_timestamp, tf) &&
          c.timestamp <= bucket(focus.exit_timestamp, tf),
      );
      let changeIndex = 0;
      const stopSeries = chart.addLineSeries({
        color: "#eab308",
        lineWidth: 2,
        lineType: 1,
        priceLineVisible: false,
        lastValueVisible: false,
        crosshairMarkerVisible: false,
        title: "Active SL",
      });
      stopSeries.setData(
        active.map((c) => {
          while (
            changeIndex + 1 < changes.length &&
            bucket(changes[changeIndex + 1].effective_timestamp, tf) <=
              c.timestamp
          )
            changeIndex++;
          return {
            time: (c.timestamp / 1000) as UTCTimestamp,
            value: changes[changeIndex].stop,
          };
        }),
      );
      const partial = chart.addLineSeries({
        color: "#c4a5ff",
        lineVisible: false,
        priceLineVisible: false,
        lastValueVisible: false,
        pointMarkersVisible: true,
        pointMarkersRadius: 4,
      });
      const points = new Map<number, number>();
      for (const a of focus.exit_fills ?? []) {
        if (a.reason === "partial_target")
          points.set(bucket(a.timestamp, tf), a.price);
      }
      partial.setData(
        [...points]
          .sort((a, b) => a[0] - b[0])
          .map(([t, v]) => ({ time: (t / 1000) as UTCTimestamp, value: v })),
      );
    }
    if (overlay) {
      for (const trace of overlay.lines) {
        if (!trace.points.length) continue;
        const line = chart.addLineSeries({
          color: trace.color,
          lineWidth: 1,
          priceLineVisible: false,
          lastValueVisible: false,
          title: trace.label,
        });
        line.setData(
          trace.points.map((p) => ({
            time: (p.timestamp / 1000) as UTCTimestamp,
            value: p.value,
          })),
        );
      }
      for (const a of overlay.marks) {
        if (a.start == null || a.end == null) continue;
        const active = rows.filter(
          (c) => c.timestamp >= a.start! && c.timestamp <= a.end!,
        );
        for (const v of a.kind === "zone"
          ? [a.low, a.high]
          : a.kind === "level"
            ? [a.price]
            : []) {
          if (v == null || !active.length) continue;
          const line = chart.addLineSeries({
            color: a.label.includes("ORDER BLOCK")
              ? "#d9a95d"
              : a.label.includes("FVG")
                ? "#58c6d5"
                : "#bca7ff",
            lineWidth: 1,
            lineStyle: 2,
            priceLineVisible: false,
            lastValueVisible: false,
          });
          line.setData(
            active.map((c) => ({
              time: (c.timestamp / 1000) as UTCTimestamp,
              value: v,
            })),
          );
        }
      }
    }
    // Draw recorded zone geometry from chart coordinates; markers/price lines remain native series.
    const shade = document.createElement("canvas");
    shade.style.cssText =
      "position:absolute;inset:0;pointer-events:none;z-index:2";
    const oldPosition = node.style.position;
    node.style.position = "relative";
    node.appendChild(shade);
    const drawZones = () => {
      const w = node.clientWidth,
        h = focus ? 390 : 340,
        dpr = window.devicePixelRatio || 1;
      shade.width = w * dpr;
      shade.height = h * dpr;
      shade.style.width = w + "px";
      shade.style.height = h + "px";
      const ctx = shade.getContext("2d");
      if (!ctx) return;
      ctx.scale(dpr, dpr);
      const paneWidth = chart.timeScale().width();
      ctx.save();
      ctx.beginPath();
      ctx.rect(0, 0, paneWidth, h - 30);
      ctx.clip();
      for (const a of overlay?.marks ?? []) {
        if (
          a.kind !== "zone" ||
          a.start == null ||
          a.end == null ||
          a.low == null ||
          a.high == null
        )
          continue;
        const bars = rows.filter(
          (c) => c.timestamp >= a.start! && c.timestamp <= a.end!,
        );
        if (!bars.length) continue;
        const l = chart
            .timeScale()
            .timeToCoordinate((bars[0].timestamp / 1000) as UTCTimestamp),
          r = chart
            .timeScale()
            .timeToCoordinate((bars.at(-1)!.timestamp / 1000) as UTCTimestamp),
          top = series.priceToCoordinate(a.high),
          bottom = series.priceToCoordinate(a.low);
        if (l == null || r == null || top == null || bottom == null) continue;
        const x = Math.max(0, l - 3),
          right = Math.min(paneWidth, r + 3);
        if (right <= x) continue;
        ctx.fillStyle = a.label.includes("ORDER BLOCK")
          ? "rgba(217,169,93,.13)"
          : "rgba(88,198,213,.12)";
        ctx.fillRect(
          x,
          Math.min(top, bottom),
          right - x,
          Math.max(1, Math.abs(bottom - top)),
        );
      }
      ctx.restore();
    };
    chart.timeScale().subscribeVisibleLogicalRangeChange(drawZones);
    node.addEventListener("pointermove", drawZones);
    node.addEventListener("wheel", drawZones);
    chart.timeScale().fitContent();
    if (!focus && rows.length > 100)
      chart
        .timeScale()
        .setVisibleLogicalRange({
          from: rows.length - 100,
          to: rows.length + 3,
        });
    const observer = new ResizeObserver(() => {
      chart.applyOptions({ width: node.clientWidth });
      drawZones();
    });
    observer.observe(node);
    const frame = requestAnimationFrame(drawZones);
    return () => {
      cancelAnimationFrame(frame);
      observer.disconnect();
      node.removeEventListener("pointermove", drawZones);
      node.removeEventListener("wheel", drawZones);
      chart.timeScale().unsubscribeVisibleLogicalRangeChange(drawZones);
      shade.remove();
      node.style.position = oldPosition;
      chart.remove();
    };
  }, [rows, focus, tf, overlay]);
  return (
    <>
      <div ref={el} className="candles" />
      {!rows.length ? (
        <p className="notice">
          Native candles not available in this older run. Rerun backtest.
        </p>
      ) : (
        <p className="muted tiny">
          {focus
            ? "Selected trade · " +
              tf +
              " candles · markers identify display bars; exact simulated fill times and prices are in trade details."
            : `Most recent ${rows.length.toLocaleString()} native ${result.dataset.timeframe} candles · zoom / pan freely; inspect any historical trade in the journal below.`}
        </p>
      )}
    </>
  );
}
export function Curve({
  rows,
  field,
  label,
}: {
  rows: Backtest["equity"];
  field: "equity" | "drawdown_pct";
  label: string;
}) {
  const w = 720,
    h = 220,
    p = 45;
  const values = rows.map((r) => r[field]);
  const low = Math.min(...values),
    high = Math.max(...values);
  const a = rows[0]?.timestamp ?? 0,
    b = rows.at(-1)?.timestamp ?? 1;
  const coords = rows.map((r, i) => [
    p + ((r.timestamp - a) / (b - a || 1)) * (w - p - 12),
    12 + ((high - values[i]) / (high - low || 1)) * (h - 40),
  ]);
  const line = coords
    .map(([x, y], i) => `${i ? "L" : "M"}${x.toFixed(2)},${y.toFixed(2)}`)
    .join(" ");
  const color =
    field === "equity" && (values.at(-1) ?? 0) >= (values[0] ?? 0)
      ? "#57cdb5"
      : "#f07586";
  return (
    <svg
      className="curve"
      viewBox={`0 0 ${w} ${h}`}
      role="img"
      aria-label={label}
    >
      <defs>
        <linearGradient id={`grad-${field}`} x1="0" y1="0" x2="0" y2="1">
          <stop stopColor={color} stopOpacity=".22" />
          <stop offset="100%" stopColor={color} stopOpacity="0" />
        </linearGradient>
      </defs>
      {[0, 1, 2, 3, 4].map((i) => (
        <g key={i}>
          <line
            x1={p}
            x2={w - 12}
            y1={12 + (i * (h - 40)) / 4}
            y2={12 + (i * (h - 40)) / 4}
            stroke="#263446"
          />
          <text x={p - 5} y={16 + (i * (h - 40)) / 4} textAnchor="end">
            {fmt(high - ((high - low) * i) / 4, field === "equity" ? 0 : 1)}
          </text>
        </g>
      ))}
      {coords.length > 0 && (
        <>
          <path
            d={`${line} L${coords.at(-1)![0]},${h - 28} L${coords[0][0]},${h - 28} Z`}
            fill={`url(#grad-${field})`}
          />
          <path d={line} stroke={color} fill="none" strokeWidth="1.8" />
        </>
      )}
      <text x={p} y={h - 5}>
        {date(a).slice(0, 10)}
      </text>
      <text x={w - 12} y={h - 5} textAnchor="end">
        {date(b).slice(0, 10)}
      </text>
    </svg>
  );
}
export function Bars({
  rows,
}: {
  rows: { label: string; value: number | null }[];
}) {
  const scale = Math.max(1, ...rows.map((r) => Math.abs(r.value ?? 0)));
  return (
    <div className="bars">
      {rows.map((r, i) => (
        <div className="barrow" key={i}>
          <span title={r.label}>{r.label}</span>
          <div className="bartrack">
            <div className="zero" />
            {r.value !== null && (
              <div
                className={r.value >= 0 ? "bar positive" : "bar negative"}
                style={{
                  width: `${(Math.abs(r.value) / scale) * 50}%`,
                  left: `${r.value >= 0 ? 50 : 50 - (Math.abs(r.value) / scale) * 50}%`,
                }}
              />
            )}
          </div>
          <b
            className={
              r.value === null
                ? ""
                : r.value >= 0
                  ? "positive-text"
                  : "negative-text"
            }
          >
            {r.value === null ? "—" : `${fmt(r.value)}%`}
          </b>
        </div>
      ))}
    </div>
  );
}
