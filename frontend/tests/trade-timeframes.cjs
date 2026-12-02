// Run after compiling src/api.ts, src/tradeTimeframe.ts and src/tradeGraphic.ts to CommonJS.
const assert = require("node:assert/strict");
const path = require("node:path");
const dir = path.resolve(process.argv[2]);
const {
  tradeRows,
  resample,
  bucket,
  defaultFrame,
  supported,
  partialEdges,
} = require(path.join(dir, "tradeTimeframe.js"));
const { snapshotSVG } = require(path.join(dir, "tradeGraphic.js"));
const rows = Array.from({ length: 768 }, (_, i) => ({
  timestamp: i * 300000,
  open: 100 + i,
  high: 102 + i,
  low: 99 + i,
  close: 101 + i,
  volume: 2,
}));
const trade = {
  entry_timestamp: 19 * 300000,
  exit_timestamp: 700 * 300000,
  entry: 119,
  exit: 801,
  stop: 110,
  target: 850,
  direction: "long",
  net_pnl: 30,
};
const result = {
  dataset: { timeframe: "5m" },
  trade_evidence: {
    continuous: true,
    rows: rows.map((c) => [
      c.timestamp,
      c.open,
      c.high,
      c.low,
      c.close,
      c.volume,
    ]),
    windows: [{ parts: [[0, rows.length]], split: false }],
  },
};
const extracted = tradeRows(result, 0);
assert.deepEqual(extracted, rows);
assert.equal(defaultFrame(rows, "5m"), "1h");
for (const [tf, n] of [
  ["5m", 768],
  ["15m", 256],
  ["1h", 64],
  ["4h", 16],
]) {
  const bars = resample(extracted, "5m", tf);
  assert.equal(bars.length, n);
  const k = rows.length / n;
  assert.deepEqual(bars[0], {
    timestamp: 0,
    open: 100,
    high: 101 + k,
    low: 99,
    close: 100 + k,
    volume: 2 * k,
  });
  assert.equal(bars.at(-1).close, rows.at(-1).close);
  assert(bars.some((c) => c.timestamp === bucket(trade.entry_timestamp, tf)));
  assert(bars.some((c) => c.timestamp === bucket(trade.exit_timestamp, tf)));
  const svg = snapshotSVG([bars], trade, tf, 0, "5m", false);
  assert(svg.includes(">IN</text>"));
  assert(svg.includes(">OUT</text>"));
  assert(!svg.includes("ENTRY WINDOW"));
  assert(!svg.includes("EXIT WINDOW"));
  assert(svg.includes(tf));
}
assert(!supported("15m", "5m"));
assert.deepEqual(resample(rows, "15m", "5m"), []);
assert(partialEdges(rows.slice(1), "5m", "4h"));
assert(!partialEdges(rows, "5m", "4h"));
assert.deepEqual(
  tradeRows(
    {
      trade_evidence: {
        rows: [],
        windows: [
          {
            parts: [
              [0, 2],
              [3, 4],
            ],
            split: true,
          },
        ],
      },
    },
    0,
  ),
  [],
);
console.log(
  "PASS: continuous extraction, 5m/15m/1h/4h OHLC, entry/exit markers, selected SVG, partial edges, no fabricated finer data.",
);
