const assert = require("node:assert/strict"),
  path = require("node:path");
const { comparison, decision, changeSteps } = require(
  path.resolve(process.argv[2], "researchSummary.js"),
);
const original = {
  total_trades: 40,
  win_rate_pct: 30,
  net_return_pct: -10,
  max_drawdown_pct: 20,
  net_profit: -1000,
};
const selected = {
  total_trades: 30,
  win_rate_pct: 40,
  net_return_pct: -5,
  max_drawdown_pct: 12,
  net_profit: -500,
};
const r = {
  final_holdout: { original, selected_only: selected },
  selection: {
    selected_id: "v2",
    accepted_variant: true,
    verdict: "NO_VALIDATED_EDGE",
  },
  experiments: [
    { id: "original" },
    { id: "v1", hypothesis: { label: "SL" } },
    { id: "v2", hypothesis: { label: "Target", parent_id: "v1" } },
  ],
};
let rows = comparison(r);
assert.equal(rows.find((x) => x.key === "win_rate_pct").delta, 10);
assert.equal(rows.find((x) => x.key === "max_drawdown_pct").delta, -8);
assert.equal(rows.find((x) => x.key === "max_drawdown_pct").favorable, true);
assert.equal(rows.find((x) => x.key === "total_trades").favorable, null);
assert.equal(decision(r).tone, "bad");
assert.deepEqual(
  changeSteps(r).map((x) => x.id),
  ["v1", "v2"],
);
r.final_holdout.selected_only = {
  ...selected,
  total_trades: 0,
  win_rate_pct: null,
  net_return_pct: 0,
};
assert.equal(
  comparison(r).find((x) => x.key === "net_return_pct").selected,
  null,
);
assert.equal(decision(r).title, "Not enough evidence");
r.final_holdout.selected_only = {
  ...selected,
  net_return_pct: 5,
  max_drawdown_pct: 25,
};
r.selection.verdict = "IMPROVEMENT_NOT_CONFIRMED";
assert.equal(decision(r).title, "Improvement did not hold up");
r.selection.selected_id = "original";
r.selection.accepted_variant = false;
r.selection.verdict = "POSITIVE_IN_TESTS_NOT_PROVEN";
assert.deepEqual(changeSteps(r), []);
assert.equal(decision(r).title, "Keep the original for further testing");
console.log(
  "PASS: final-test deltas, no-trade handling, lower drawdown, negative-edge warning, retained original, follow-up steps",
);
