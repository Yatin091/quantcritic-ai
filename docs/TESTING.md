# Testing and release evidence

## Recorded local results

These results are from the developer's Mac terminal logs and reviewed report exports, not a separate independent certification.

| Check | Result |
| --- | --- |
| Backend pytest before and after formatting | 430 passed, 1 dependency deprecation warning; final clean staging export 9.02 s |
| Frontend dependency install in clean staging export | `npm ci` succeeded, 0 vulnerabilities reported at that time |
| Frontend test runner in working repository | 8/8 suites passed, including 16 execution-cost assertions |
| TypeScript and Vite production build after formatting | Passed |
| Git whitespace validation | Passed before formatting commit |
| Manual TradingView checks | Developer reported completed trade spot-checks; individual evidence not included here |
| Initial secret check | Common key patterns returned no filenames; not exhaustive |

The initial clean-export frontend invocation failed because legacy tests require a compiled module directory argument. `frontend/tests/run-all.cjs` resolves this by transpiling utilities and supplying that path. The corrected runner passed locally. A final clean checkout with this runner and a freshly installed backend environment is still required before asserting a complete fresh-install pass.

## Frontend suite coverage

- Managed exit charts, position-sizing report and theoretical RPT disclosure.
- Profit-lock charts and exported audit details.
- Research summary and negative-edge handling.
- Prompt cost settings (16 assertions).
- Sizing configuration, strategy annotations and trade timeframe aggregation.

Backend suite includes parser repair, semantic rules, indicators, higher-timeframe alignment, scheduled execution, risk sizing, SMC rules, managed exits, research and signal coverage. Passing tests do not establish universal correctness.

## Example acceptance report

BTCUSDT 1h, Binance, engine 1.0.3; report window 2024-11-18 through 2026-11-25 exclusive, 17,688 candles. 161 closed trades, 46.58% win rate, $10,000 starting balance, $10,271 ending balance, +2.71% return, 15.43% drawdown, zero modeled fees/slippage intentionally selected. A 7-day difference from the requested start was not independently verified as a warm-up period. This run is not evidence of profitability under realistic costs.

Earlier exports exercise EMA, MTF, price-action rules, partial profit, breakeven, locks and ATR trailing. Historical requests and explicitly corrected variants are in `backend/examples/release_requests/`; a corrected request is not a claim that its replay has been performed.

## Reproduce checks

```bash
# backend/ with activated environment
python -m pytest -q
# frontend/
npm ci
npm test
npm run build
```

The frontend runner requires no manual compiled module path. Synthetic fixtures are for software testing, not performance evaluation. For CLI/UI parity and optional market audits, see [release guide](../RELEASE_GUIDE.md). A `PARTIAL` audit is not a comprehensive execution certification.
