const assert = require("node:assert/strict"),
  path = require("node:path");
const { applySizing } = require(
  path.resolve(process.argv[2], "sizingConfig.js"),
);
const original = {
  name: "test",
  market: { symbol: "BTCUSDT", timeframe: "5m" },
  schedule: { allowed_weekdays: ["monday"] },
  risk: {
    account_risk_percent: null,
    account_risk_usdt: null,
    fixed_quantity: 0.05,
    max_notional_multiple: 1,
    stop_loss: { type: "price_distance", value: 200 },
  },
};
for (const v of ["1", "3", "25", "100"]) {
  const a = applySizing(original, v);
  assert.equal(a.risk.account_risk_percent, Number(v));
  assert.equal(a.risk.fixed_quantity, null);
  assert.equal(a.risk.account_risk_usdt, null);
  assert.equal(a.risk.max_notional_multiple, null);
  assert.equal(a.risk.sizing_policy, "rpt_initial");
  assert.deepEqual(a.schedule, original.schedule);
  assert.deepEqual(a.risk.stop_loss, original.risk.stop_loss);
}
assert.equal(original.risk.fixed_quantity, 0.05);
assert.equal(original.risk.max_notional_multiple, 1);
for (const v of ["", "NaN", "Infinity", "0", "-1", "101"])
  assert.throws(() => applySizing(original, v));
console.log(
  "PASS: RPT-only override, no cap, legacy fields cleared, protected rules, immutable original, invalid values",
);
