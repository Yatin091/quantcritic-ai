const assert = require("node:assert/strict"),
  path = require("node:path");
const { tradeOverlay } = require(
  path.resolve(process.argv[2], "tradeAnnotations.js"),
);
const { snapshotSVG } = require(
  path.resolve(process.argv[2], "tradeGraphic.js"),
);
const rows = Array.from({ length: 5 }, (_, i) => ({
  timestamp: i * 300000,
  open: 100 + i,
  high: 103 + i,
  low: 98 + i,
  close: 102 + i,
  volume: 1,
}));
const t = {
  entry_timestamp: 600000,
  exit_timestamp: 1200000,
  entry: 102,
  exit: 105,
  stop: 99,
  target: 110,
  direction: "long",
  net_pnl: 2,
};
const annotations = [
  {
    kind: "zone",
    timestamp: 300000,
    start: 0,
    end: 600000,
    low: 99,
    high: 101,
    price: 100,
    label: "ORDER BLOCK",
    detail: "recorded zone",
  },
  {
    kind: "marker",
    timestamp: 300000,
    price: 103,
    label: "fast crosses above slow",
    detail: "confirmed crossover",
  },
  {
    kind: "marker",
    timestamp: 900000,
    price: 102,
    label: "BE active",
    detail: "next bar",
  },
];
const result = {
  dataset: { timeframe: "5m" },
  trades: [t],
  trade_evidence: {
    rows: rows.map((c) => [
      c.timestamp,
      c.open,
      c.high,
      c.low,
      c.close,
      c.volume,
    ]),
    windows: [{ parts: [[0, 5]], split: false }],
    annotations: [annotations],
    indicators: [
      {
        id: "ema",
        label: "EMA 20",
        timeframe: "5m",
        values: [null, 100, 101, 102, 103],
      },
    ],
  },
};
const overlay = tradeOverlay(result, t, rows, "5m", 0);
assert.equal(overlay.lines[0].points.length, 4);
assert.deepEqual(overlay.lines[0].points[0], { timestamp: 300000, value: 100 });
assert.equal(overlay.marks.length, 3);
const svg = snapshotSVG([rows], t, "5m", 0, "5m", false, overlay);
for (const label of [
  "ORDER BLOCK",
  "EMA 20",
  "fast crosses above slow",
  "BE active",
  'fill-opacity=".19"',
])
  assert(svg.includes(label), label);
assert(!svg.includes("NaN"));
assert.deepEqual(tradeOverlay(result, t, rows, "15m"), {
  marks: [],
  lines: [],
});
console.log(
  "PASS: original EMA values, recorded zone rectangle, crossover and BE markers, native timeframe guard",
);
