# Limitations and responsible use

QuantCritic is a historical research application, not a trading system or investment recommendation.

| Area | Boundary |
| --- | --- |
| Natural language | Local rules and Gemini may misinterpret ambiguous instructions. Approval and semantic checks are not exhaustive. |
| Price action | OB, FVG, liquidity sweep and structure concepts use explicit programmatic definitions. They may differ from a trader's discretionary interpretation. |
| Data | Public history depends on exchange access, symbol coverage, UTC alignment and available history. Warm-up can reduce actionable signals. Synthetic fixtures are not market data. |
| Intrabar execution | OHLC does not contain tick chronology. Stop-first is conservative when stop and target ordering is ambiguous; gaps can exceed risk. |
| Costs | Fee and slippage settings are per fill. They are modeled assumptions, not actual venue quotes. Zero-cost results are explicitly labeled. Funding and market impact are not modeled. |
| Sizing | Theoretical RPT may exceed capital and omits margin/liquidation and exchange quantity constraints. Do not interpret its quantity as executable leverage. |
| Research | Finite candidates, sample size and repeated holdout inspection can create selection bias. Walk-forward and bootstrap are diagnostics, not forecasts. |
| Verification | Tests, matching runs and manual spot-checks cover selected properties. A partial market audit does not certify every signal, indicator or execution path. |
| Deployment | Local research prototype; no live order execution or claim of production-grade hosting, authentication or multi-user isolation. |

Negative results are legitimate outputs. No strategy is guaranteed to produce profit. Never share API keys or private trading-platform code.
