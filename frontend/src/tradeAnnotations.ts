import type { Backtest, Trade, Candle } from "./api";
export type Annotation = {
  kind: "marker" | "level" | "zone";
  timestamp: number;
  price: number;
  label: string;
  detail: string;
  start?: number;
  end?: number;
  low?: number;
  high?: number;
};
export type IndicatorTrace = {
  label: string;
  color: string;
  points: { timestamp: number; value: number }[];
};
export type TradeOverlay = { marks: Annotation[]; lines: IndicatorTrace[] };
export function tradeOverlay(
  result: Backtest,
  trade: Trade,
  rows: Candle[],
  tf: string,
  index?: number,
): TradeOverlay {
  const evidence = result.trade_evidence;
  if (!evidence || tf !== result.dataset.timeframe)
    return { marks: [], lines: [] };
  const n = index ?? result.trades.indexOf(trade);
  const window = evidence.windows[n];
  if (!window) return { marks: [], lines: [] };
  const wanted = new Set(rows.map((c) => c.timestamp));
  const indices: number[] = [];
  for (const [lo, hi] of window.parts)
    for (let i = lo; i < hi; i++)
      if (wanted.has(evidence.rows[i][0])) indices.push(i);
  const colors = ["#f5b942", "#8da8ff", "#d1a3f5", "#61d4d4", "#e99d9d"];
  return {
    marks: evidence.annotations?.[n] ?? [],
    lines: (evidence.indicators ?? []).map((x, i) => ({
      label: x.label,
      color: colors[i % colors.length],
      points: indices.flatMap((j) => {
        const v = x.values[j];
        return typeof v === "number" && Number.isFinite(v)
          ? [{ timestamp: evidence.rows[j][0], value: v }]
          : [];
      }),
    })),
  };
}
