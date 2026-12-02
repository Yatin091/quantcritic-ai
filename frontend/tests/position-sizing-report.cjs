const assert = require("node:assert/strict"),
  path = require("node:path");
const { backtestReport } = require(
  path.resolve(process.argv[2], "BacktestReport.js"),
);
const t = {
  entry_timestamp: 0,
  exit_timestamp: 300000,
  entry: 88000,
  exit: 87800,
  stop: 87800,
  target: 89200,
  direction: "long",
  quantity: 10000 / 88000,
  net_pnl: -22.727272727,
  fees: 0,
  exit_reason: "stop",
  position_sizing: {
    equity: 10000,
    requested_risk: 300,
    requested_risk_pct: 3,
    planned_risk: 22.727272727,
    effective_risk_pct: 0.227272727,
    risk_based_quantity: 1.5,
    capital_limited_quantity: 10000 / 88000,
    executed_quantity: 10000 / 88000,
    limits: ["capital_limit"],
  },
};
const report = backtestReport({
  strategy: "test",
  engine_version: "0.9.9.2",
  data_source: "inline",
  dataset: {
    timeframe: "5m",
    start_ms: 0,
    end_ms_exclusive: 600000,
    candles: 2,
    sha256: "fixture",
  },
  metrics: {
    net_profit: -22.727272727,
    net_return_pct: -0.227272727,
    max_drawdown_pct: 0.227272727,
    total_trades: 1,
    win_rate_pct: 0,
    total_fees: 0,
  },
  initial_capital: 10000,
  final_capital: 9977.272727,
  equity: [{ equity: 10000 }, { equity: 9977.272727 }],
  trades: [t],
  diagnostics: [],
});
for (const x of [
  "Position sizing evidence",
  "3.000%",
  "0.227%",
  "1.50000000",
  "0.11363636",
  "capital_limit",
])
  assert(report.includes(x), x);
console.log(
  "PASS: requested versus effective risk, quantity and cap reason in exported report",
);

const u = structuredClone(t);
u.quantity = 1.5;
u.net_pnl = -300;
Object.assign(u.position_sizing, {
  sizing_mode: "rpt_research",
  planned_risk: 300,
  effective_risk_pct: 3,
  capital_limited_quantity: null,
  executed_quantity: 1.5,
  limits: [],
});
const rr = backtestReport({
  strategy: "RPT",
  engine_version: "0.9.9.4",
  data_source: "inline",
  dataset: {
    timeframe: "5m",
    start_ms: 0,
    end_ms_exclusive: 600000,
    candles: 2,
    sha256: "fixture",
  },
  metrics: {
    net_profit: -300,
    net_return_pct: -3,
    max_drawdown_pct: 3,
    total_trades: 1,
    win_rate_pct: 0,
    total_fees: 0,
  },
  initial_capital: 10000,
  final_capital: 9700,
  equity: [{ equity: 10000 }, { equity: 9700 }],
  trades: [u],
  diagnostics: [],
});
assert(rr.includes("theoretical RPT; no margin/liquidation model"));
assert(rr.includes("1.50000000"));
assert(!rr.includes("<th>Capital qty</th>"));
assert(!rr.includes("Risk sizing is capped"));
console.log(
  "PASS: RPT report contains explicit theoretical model and no capital quantity column",
);

const v = structuredClone(u);
Object.assign(v.position_sizing, {
  sizing_mode: "rpt_initial",
  risk_base: 10000,
  risk_basis: "starting_balance",
  equity: 13550.54,
});
const fixed = backtestReport({
  strategy: "Fixed base RPT",
  engine_version: "0.9.9.5",
  data_source: "inline",
  dataset: {
    timeframe: "5m",
    start_ms: 0,
    end_ms_exclusive: 600000,
    candles: 2,
    sha256: "fixture",
  },
  metrics: {
    net_profit: 3250.54,
    net_return_pct: 32.5054,
    max_drawdown_pct: 3,
    total_trades: 1,
    win_rate_pct: 0,
    total_fees: 0,
  },
  initial_capital: 10000,
  final_capital: 13250.54,
  equity: [{ equity: 10000 }, { equity: 13250.54 }],
  trades: [v],
  diagnostics: [],
});
assert(fixed.includes("Starting balance (risk basis)"));
assert(fixed.includes("RPT uses fixed starting balance"));
assert(!fixed.includes("13,550.54"));
assert(!fixed.includes("<th>Capital qty</th>"));
console.log(
  "PASS: fixed starting-balance report uses original risk basis, not changing equity",
);
