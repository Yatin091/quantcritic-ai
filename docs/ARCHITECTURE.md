# System architecture

Engine v1.0.3 · Local full-stack research terminal

## Design principles

- Separate probabilistic language interpretation from deterministic strategy evaluation.
- Make approved rules, settings and assumptions inspectable before execution.
- Preserve time causality and record decisions for audit.
- Treat candidate research as a bounded experiment rather than a profit promise.

```mermaid
flowchart LR
  UI[React + TypeScript] --> API[FastAPI]
  API --> P[Local parser / Gemini]
  P --> S[Pydantic strategy contract]
  S --> Q[Semantic audit and review]
  Q --> UI
  UI --> B[Approved backtest request]
  B --> E[Execution engine]
  M[Public exchange OHLCV] --> V[Data validation and UTC alignment]
  V --> E
  E --> L[Trades, fills, stops, equity]
  L --> A[Analytics and diagnostics]
  A --> R[Bounded research]
  R --> H[Chronological selection and holdout]
  L --> UI
  H --> UI
```

## Responsibilities

| Module group | Responsibilities |
| --- | --- |
| `main.py`, `research_api.py`, `schemas.py` | HTTP interface, typed strategy and request validation |
| `agent.py`, `language.py`, `semantic_audit.py`, `semantic_equivalence.py`, `corrections.py` | Natural-language interpretation, recognized requirements, correction and equivalence checks |
| `market_data.py`, `history.py`, `multitimeframe.py` | Historical candles, coverage and higher-timeframe alignment |
| `indicators.py`, `price_action.py`, `smc_rules.py`, `flexible.py`, `structured_ema.py` | Indicator series and supported rule/event evaluation |
| `backtester.py`, `entry_policy.py`, `scheduled.py`, `position_sizing.py`, `exit_management.py` | Historical execution, sizing and trade management |
| `analytics.py`, `research_v4.py`, `research_analyst.py`, `targeted_research.py` | Metrics, candidate hypotheses and research evaluation |
| `execution_audit.py`, `market_audit.py`, `compare_runs.py`, `trade_evidence.py` | Recorded execution checks, market comparison and reproducibility evidence |
| `frontend/src/` | Strategy review, configuration, charts, research presentation and export |

## Strategy contract

The DSL is structured JSON validated by Pydantic. It describes market/timeframe, direction, indicators, conditions or sequential events, entry policy, risk and exit management. The schema is versioned in the repository; see [DSL](dsl.md), [schema](strategy.schema.json) and API Swagger. Recognized-clause validation and explicit user approval reduce interpretation errors but do not guarantee that all subjective language has been captured. Arbitrary generated executable code is not run.

## Historical execution and audit

The engine evaluates completed-candle signals and models next-open entry where configured. Higher-timeframe references use completed UTC buckets. Managed exits may update protective stops after a completed bar, becoming active on the next execution candle. Stop-first is the conservative policy for ambiguous stop/target ordering. Gaps and costs can cause deviations from nominal planned risk.

Risk-normalized theoretical RPT uses the distance between entry and initial stop and the selected risk basis; it may deliberately bypass exposure constraints. Other supported sizing modes have their own constraints. Reports disclose the model. Partial exits allocate portions of the original position, not necessarily the remaining quantity. Execution fees and slippage are specified per fill; breakeven at entry price need not be net zero after costs.

## Research

The critic produces deterministic diagnostics from historical evidence. Optional Gemini proposes structured hypotheses, not actual fills or P&L. The documented chronological development/validation/holdout protocol keeps candidate selection separate from final evaluation. Research levels bound the number of experiments; supported robustness diagnostics include cost stress, walk-forward and conditional bootstrap. Exact gates depend on the selected research mode. Reusing previously inspected holdout dates undermines independence.

## Data and trust boundary

Market history is fetched from public data services; no exchange trading credentials are required. The Gemini key belongs only in backend `.env`. Reports contain exact strategy settings and data fingerprints where available, not model weights. Local caches and exports should not be published. An execution ledger or matching CLI/UI run is evidence of specific properties, not a proof of every strategy or every market candle.
