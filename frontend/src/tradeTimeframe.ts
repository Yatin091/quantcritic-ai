import type { Candle, Backtest } from "./api";
export const intervalMs: Record<string, number> = {
  "1m": 60000,
  "5m": 300000,
  "15m": 900000,
  "30m": 1800000,
  "1h": 3600000,
  "4h": 14400000,
  "1d": 86400000,
};
export const displayFrames = (base: string) =>
  Array.from(new Set([base, "5m", "15m", "1h", "4h"])).sort(
    (a, b) => intervalMs[a] - intervalMs[b],
  );
export const supported = (base: string, tf: string) =>
  !!intervalMs[base] &&
  !!intervalMs[tf] &&
  intervalMs[tf] >= intervalMs[base] &&
  intervalMs[tf] % intervalMs[base] === 0;
export const bucket = (stamp: number, tf: string) =>
  Math.floor(stamp / intervalMs[tf]) * intervalMs[tf];
export function tradeRows(result: Backtest, index: number): Candle[] {
  const e = result.trade_evidence,
    w = e?.windows[index];
  if (!e || !w || w.split || w.parts.length !== 1) return [];
  const [a, b] = w.parts[0];
  return e.rows
    .slice(a, b)
    .map(([timestamp, open, high, low, close, volume]) => ({
      timestamp,
      open,
      high,
      low,
      close,
      volume,
    }));
}
export function resample(rows: Candle[], base: string, tf: string): Candle[] {
  if (!supported(base, tf)) return [];
  if (base === tf) return rows;
  const out: Candle[] = [];
  for (const c of rows) {
    const timestamp = bucket(c.timestamp, tf),
      last = out.at(-1);
    if (last?.timestamp === timestamp) {
      last.high = Math.max(last.high, c.high);
      last.low = Math.min(last.low, c.low);
      last.close = c.close;
      last.volume += c.volume;
    } else out.push({ ...c, timestamp });
  }
  return out;
}
export function defaultFrame(rows: Candle[], base: string) {
  const frames = displayFrames(base).filter((tf) => supported(base, tf));
  return (
    frames.find(
      (tf) => (rows.length * intervalMs[base]) / intervalMs[tf] <= 100,
    ) ??
    frames.at(-1) ??
    base
  );
}
export function partialEdges(rows: Candle[], base: string, tf: string) {
  if (!rows.length || base === tf) return false;
  return (
    rows[0].timestamp % intervalMs[tf] !== 0 ||
    (rows.at(-1)!.timestamp + intervalMs[base]) % intervalMs[tf] !== 0
  );
}
