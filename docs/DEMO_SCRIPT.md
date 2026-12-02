# Demo recording script

Suggested length: 4–5 minutes. Record the actual local terminal; avoid displaying `.env`, personal paths or API credentials. Do not claim a live run or audit that was not performed.

| Time | Screen | Narration |
| --- | --- | --- |
| 0:00–0:35 | Research terminal | “QuantCritic AI converts natural-language crypto strategies into validated, executable research rules and critiques the historical outcome. The AI interprets; the deterministic engine calculates.” |
| 0:35–1:20 | Strategy input and review | “Here I define an EMA crossover with a higher-timeframe filter and explicit risk. The system exposes its interpretation and asks for approval before simulation.” |
| 1:20–2:10 | Backtest configuration and results | “I select the historical window, capital and costs. Results include return, drawdown, fees and a complete trade list. A losing result is still useful evidence.” |
| 2:10–2:55 | Trade chart and HTML report | “Each recorded trade can show entry, stop, partial exits, protective stop history and final fill. Exported reports preserve the settings and dataset fingerprint.” |
| 2:55–3:40 | Critic / research | “The critic identifies weaknesses and evaluates bounded candidates against chronological data splits. A candidate is not automatically promoted because its development result looks better.” |
| 3:40–4:15 | Source tree and test output | “The backend has 430 passing tests and the frontend has eight passing suites. The application uses FastAPI, Pydantic, Gemini, React and TypeScript.” |
| 4:15–4:40 | Limitations and close | “This is a research tool, not a live execution system. OHLC ambiguity, theoretical sizing, execution costs and overfitting remain important limitations.” |

Use an existing successful report if live network access is unreliable and identify it as a previously generated report. If showing a zero-cost simulation, say so explicitly. No new strategy test is required solely for recording.
