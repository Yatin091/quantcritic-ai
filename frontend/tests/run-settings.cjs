const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const ts = require("typescript");
const Module = require("node:module");
const source = path.join(__dirname, "../src/runSettings.ts");
const compiled = ts.transpileModule(fs.readFileSync(source, "utf8"), {
  compilerOptions: {
    module: ts.ModuleKind.CommonJS,
    target: ts.ScriptTarget.ES2022,
  },
}).outputText;
const mod = new Module(source, module);
mod._compile(compiled, source);
const { readPromptCosts, assertPromptCosts, describeCosts } = mod.exports;
const cases = [
  [
    "Use trading fees of 0.04% and slippage of 0.02% per execution.",
    { feeBps: 4, slippageBps: 2 },
  ],
  ["Fee 4 bps, slippage 2 basis points", { feeBps: 4, slippageBps: 2 }],
  ["0.04% fee and 0.02% slippage", { feeBps: 4, slippageBps: 2 }],
  ["No trading fees. No slippage.", { feeBps: 0, slippageBps: 0 }],
  ["Fee 0%. Stop loss 1%, target 3R.", { feeBps: 0, slippageBps: undefined }],
  [
    "Stop 1%, risk 1%, target 3R",
    { feeBps: undefined, slippageBps: undefined },
  ],
  [
    "Exchange fee: .04 percent, price allowance 0.02%",
    { feeBps: 4, slippageBps: 2 },
  ],
];
for (const [text, expected] of cases)
  assert.deepEqual(readPromptCosts(text), expected, text);
assert.throws(() => readPromptCosts("Fee 0.04%, fee 0.03%"), /Conflicting/);
assert.throws(() => readPromptCosts("Fee 0.04% round trip"), /round trip/);
assert.throws(() => readPromptCosts("Fee 2%"), /between/);
assert.throws(() => readPromptCosts("Fee -0.04%"), /between/);
assert.throws(
  () => assertPromptCosts({ feeBps: 4, slippageBps: 2 }, 0, 0),
  /differ/,
);
assert.doesNotThrow(() => assertPromptCosts({ feeBps: 4 }, 4, 0));
assert.match(
  describeCosts({ fee_bps: 0, slippage_bps: 0 }),
  /Zero-cost simulation/,
);
assert.match(
  describeCosts({ fee_bps: 4, slippage_bps: 2 }),
  /fee 0.04%.*slippage 0.02%/,
);
assert.match(describeCosts(null), /unavailable/);
console.log("16 release cost assertions passed");
