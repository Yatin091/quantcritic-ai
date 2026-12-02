# Technical assessment — QuantCritic AI

**Project:** AI Price Action & Quantitative Strategy Backtesting Agent

**Target:** Booming Bulls Crypto & AI Team technical assessment

## Problem

Crypto strategies are often expressed in discretionary language. Turning those instructions into reproducible rules is difficult, and a profitable-looking result may conceal unrealistic execution, high costs, overfitting or ambiguous assumptions.

## Solution

QuantCritic provides a local research terminal that translates supported natural-language instructions into an approved JSON strategy, runs deterministic historical simulation, presents inspectable trade evidence and critiques the result. It handles conventional indicator strategies and explicitly defined price-action sequences rather than treating every discretionary phrase as executable.

## Technical contributions

| Capability | Design choice | Value |
| --- | --- | --- |
| Natural language | Local rules / Gemini + Pydantic DSL | Inspectable interpretation, no arbitrary generated code |
| Price action | Rule-based events, references and setup expiry | Reproducible definitions for SMC concepts |
| Multi-timeframe | Completed UTC candle alignment | Reduces higher-timeframe lookahead risk |
| Execution | Deterministic order of signals, fills and stop updates | Traceable outcomes and stated ambiguity policy |
| Risk | Explicit sizing basis, partial exits, breakeven, lock and trailing | Transparent modeled trade management |
| Critic | Diagnostics plus bounded candidate research | A losing strategy can be rejected rather than artificially promoted |
| Reproducibility | Exact request, ledger and dataset fingerprint | Inspectable historical results |

## Technology stack

Python, FastAPI, Pydantic, Gemini via Google Gen AI SDK, React, TypeScript, Vite, npm, pytest and Node-based frontend assertions. Public historical exchange data. Ruff and Prettier for formatting. Git for release snapshots.

## Evidence from the release

The developer's local logs show 430 passing backend tests, eight passing frontend suites and a successful production build. Manual TradingView trade spot-checks were reported completed by the developer. A final BTCUSDT 1h historical report showed 161 closed trades, +2.71% net return and 15.43% drawdown with intentionally zero fees/slippage; it is a functional demonstration, not a claim of profitable execution after costs. The displayed data window starts 18 November 2024 and ends 25 November 2026 exclusive; its difference from the original requested 25 November start has not been independently established as warm-up.

## Scope

No live trading, investment recommendation, universal discretionary interpretation, tick-level execution guarantee or full futures margin simulation. The tool is a research prototype suitable for technical demonstration. See [limitations](LIMITATIONS.md) and [testing](TESTING.md).
