const assert = require("node:assert/strict"),
  path = require("node:path");
const { snapshotSVG } = require(
  path.resolve(process.argv[2], "tradeGraphic.js"),
);
const { exitLabel, backtestReport } = require(
  path.resolve(process.argv[2], "BacktestReport.js"),
);
const rows = [
  {
    timestamp: 0,
    open: 87990,
    high: 88000,
    low: 87990,
    close: 88000,
    volume: 1,
  },
  {
    timestamp: 300000,
    open: 88000,
    high: 88600,
    low: 87950,
    close: 88500,
    volume: 1,
  },
  {
    timestamp: 600000,
    open: 88500,
    high: 88520,
    low: 88190,
    close: 88200,
    volume: 1,
  },
];
const t = {
  entry_timestamp: 300000,
  exit_timestamp: 600000,
  entry: 88000,
  exit: 88200,
  stop: 87800,
  target: 89200,
  direction: "long",
  net_pnl: 20,
  fees: 0,
  exit_reason: "stop",
  active_stop: 88200,
  stop_history: [
    { effective_timestamp: 300000, stop: 87800, reason: "initial_stop" },
    {
      effective_timestamp: 600000,
      stop: 88200,
      previous_stop: 87800,
      reason: "profit_lock",
      lock_r: 1,
      trigger_r: 3,
      trigger_mode: "touch",
      trigger_price: 88600,
    },
  ],
};
const svg = snapshotSVG([rows], t, "5m", 0, "5m", false, {
  lines: [],
  marks: [
    {
      kind: "marker",
      timestamp: 600000,
      price: 88200,
      label: "+1R locked",
      detail: "3R touch",
    },
  ],
});
assert(svg.includes("+1R locked"));
assert(svg.includes('stroke="#eab308"'));
assert(!svg.includes("NaN"));
assert.equal(exitLabel(t), "profit-lock stop");
const report = backtestReport({
  strategy: "test",
  engine_version: "0.9.9",
  data_source: "inline",
  dataset: {
    timeframe: "5m",
    start_ms: 0,
    end_ms_exclusive: 900000,
    candles: 3,
    sha256: "fixture",
  },
  metrics: {
    net_profit: 20,
    net_return_pct: 0.2,
    max_drawdown_pct: 0,
    total_trades: 1,
    win_rate_pct: 100,
    total_fees: 0,
  },
  initial_capital: 10000,
  final_capital: 10020,
  equity: [{ equity: 10000 }, { equity: 10020 }],
  trades: [t],
  diagnostics: [],
});
for (const x of [
  "Locked price R",
  "1.00R",
  "profit-lock stop",
  "88,200.00",
  "3R touch @ 88,600.00",
])
  assert(report.includes(x), x);
console.log(
  "PASS: +1R marker, active stop line, stop label and exported audit details",
);
