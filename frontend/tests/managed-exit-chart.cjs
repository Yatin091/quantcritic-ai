const assert = require("node:assert/strict");
const path = require("node:path");
const { snapshotSVG } = require(
  path.resolve(process.argv[2], "tradeGraphic.js"),
);
const { resample } = require(
  path.resolve(process.argv[2], "tradeTimeframe.js"),
);
const rows = Array.from({ length: 48 }, (_, i) => ({
  timestamp: i * 300000,
  open: 100 + i,
  close: 101 + i,
  high: 102 + i,
  low: 99 + i,
  volume: 2,
}));
const t = {
  entry_timestamp: 300000,
  exit_timestamp: 45 * 300000,
  entry: 101,
  exit: 146,
  stop: 99,
  target: 150,
  direction: "long",
  net_pnl: 10,
  stop_history: [
    { effective_timestamp: 300000, stop: 99, reason: "initial_stop" },
    { effective_timestamp: 12 * 300000, stop: 101, reason: "breakeven" },
    { effective_timestamp: 24 * 300000, stop: 120, reason: "trailing_stop" },
  ],
  exit_fills: [
    { timestamp: 10 * 300000, price: 111, reason: "partial_target" },
    { timestamp: 45 * 300000, price: 146, reason: "target" },
  ],
};
for (const tf of ["5m", "15m", "1h", "4h"]) {
  const svg = snapshotSVG([resample(rows, "5m", tf)], t, tf, 0, "5m");
  assert(svg.includes('stroke="#eab308"'));
  assert(svg.includes('fill="#c4a5ff"'));
  assert(svg.includes("Gold: active SL"));
  assert(svg.includes(">IN</text>"));
  assert(svg.includes(">OUT</text>"));
  assert(!svg.includes("NaN"));
}
console.log(
  "PASS: managed stop path, partial fill markers, and entry/exit markers at all four display timeframes",
);
