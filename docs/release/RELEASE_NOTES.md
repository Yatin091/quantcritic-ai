# QuantCritic AI — submission stabilization (engine 1.0.3)

## Scope
This release copy is built from the installed Mac project, not a reconstruction of unavailable source. It preserves the installed engine, strategy parser (including legacy compatibility profiles), research agent, UI, and approved strategy semantics. The upgrade edits three existing source files and adds a separate cost-settings module and regression tests. Engine version remains 1.0.3 because the engine execution logic is not changed.

## Evidence from supplied historical reports

| Report | Strategy | Trades | Net return | Fee / slippage (bps per fill) | Release decision |
|---|---|---:|---:|---|---|
| 2 | BTC 15m OB rejection | 153 | +15.39% | 0 / 0 | Preserve legacy detector and original request; no unsupported trade-count target. |
| 3 | BTC 5m sweep / CHoCH / FVG | 1101 | +1.33% | 0 / 0 | Preserve tested detection/management. |
| 4 | ETH 15m EMA/MACD/RSI | 1350 | +123.46% | 0 / 0 | Zero-cost historical output; do not present as cost-adjusted. |
| 5 | BTC scheduled daily direction | 726 | -40.12% | 0 / 0 | Fix false cost diagnostic; loss is not itself a software bug. |
| 6 | SOL 15m EMA 12/21 | 2560 | +140.48% | 0 / 0 | Zero-cost historical output. |
| 7 | ETH 4h / daily EMA | 29 | -5.35% | 0 / 0 | Fix false cost diagnostic; corrected daily-close variant supplied separately. |
| 8 | BTC 1h managed exits | 290 | -18.43% | 4 / 2 | Preserve partial, breakeven and profit-lock rules. |
| 9 | ETH 1h ATR trailing | 315 | -29.86% | 0 / 0 | Explicit 4 / 2 requested but exported request had 0 / 0; corrected request supplied. |

These are historical report values, not rerun results. Report numbers refer to uploaded HTML filenames, not necessarily the earlier conversational test IDs.

### Confirmed fixes
- `analytics.py`: a zero-fee losing run no longer triggers a warning that fees exceed positive profit. Positive fees contributing to a loss still trigger a cost warning.
- `runSettings.ts` + `main.tsx`: explicit English fee/slippage percent or bps values are carried from a successful prompt interpretation to execution settings, then checked before both backtest and research. The user can restore those values. Ambiguous round-trip and conflicting values are rejected when recognized. The settings remain visible; if a cost is unspecified, the existing setting is retained. This is a bounded cost extractor, not a general NLP parser or a backend contract for clients using the API directly.
- `BacktestReport.ts`: applied fee and slippage assumptions appear visibly at the top, with a zero-cost warning. Historical results are not retroactively altered.
- Preserves approved OB/FVG and liquidity-sweep definitions, no forced threshold changes or synthetic trade-count targets. Previous compatibility request files for conversational tests 3/4/7 are provided, with the corrected HTF close operands. Those are alternate, explicitly reviewed strategies, not replacements for already-approved requests. Exact historical request exports for reports 2–9 and the cost-corrected report 9 are included.

## Known limitations / release gates
- The installed Mac source and its full dependency tree were not available in the chat. Three source transforms were checked against recovered prior archives; actual local source may differ. If preflight refuses, upload the conflicting file(s); do not force overwrite.
- No live exchange or Gemini call, complete local pytest run, full Vite build or browser verification was performed for this stabilization package. Standalone cost-module checks, syntax checks, isolated diagnostics regression and finalizer fixture tests were performed. Run the existing automated suite and build once locally; no additional manual market strategy testing is requested.
- TradingView manual verification was confirmed by the project owner, not independently performed here.
- Current API cost settings are authoritative. Direct API calls must explicitly send the desired `settings`. The existing engine preserves its documented intrabar and RPT theoretical exposure limitations, including no futures funding or margin/liquidation model. Daily EMA warmup and native-close semantics must be documented. Do not claim real executable returns, independently verified accuracy or guaranteed profits.
- Historical exports remain unchanged. New results from corrected requests may differ; do not relabel the original results as corrected.
- The local release copy excludes common credentials/state paths, dependencies and generated files; still inspect code and config for hardcoded secrets before publishing. Recreate local runtime directories if necessary.
