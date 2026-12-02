# QuantCritic AI

**AI Price Action & Quantitative Strategy Backtesting Agent** — backend prototype (v0.1.0).

An independently implemented, research-only tool that translates natural-language strategies into a validated JSON DSL, evaluates indicator and sequential price-action rules on historical cryptocurrency candles, simulates trades, calculates performance, and tests a bounded strategy modification. No real-money execution, exchange credentials, or Test2Trade source code are required.

## Quick start (macOS / Linux)

Use Python 3.11 or 3.12 (the core was also tested in Python 3.13). From this repository:

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
python -m pytest -q
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Open http://127.0.0.1:8000/docs for the interactive API. `/health` checks local availability. The demo dataset is deterministic synthetic OHLCV, not real BTC prices. All offline tests work without credentials.

In a second terminal, activate the same virtual environment from `backend/`:

```bash
python -m app.cli examples/ema.json --output ema_result.json
python -m app.cli examples/price_action.json --output price_action_result.json
python -m app.cli examples/ema.json --research --output research_result.json
```

The example JSONs are complete API request bodies. To use Swagger, copy one into `POST /api/backtest`. Results contain individual trade traces, net P&L, fees, equity curve, risk metrics and deterministic diagnostics. The offline research command tests a fixed ADX filter, **not an LLM suggestion**.

## AI setup

Get a Gemini API key from Google AI Studio. Set a model ID available to your account (model availability changes), keeping the key server-side.

```bash
cp .env.example .env
# Edit .env and set GEMINI_API_KEY and GEMINI_MODEL
```

Restart Uvicorn. Call `POST /api/strategy/parse` with e.g.:

```json
{"text":"BTCUSDT 15m, long only. Buy next candle open when EMA 9 crosses above EMA 21 and RSI 14 > 50. Risk 1% of equity, no leverage, 1% stop, 3R target."}
```

Inspect the returned questions, assumptions, and draft DSL. The draft is never automatically executed; send an approved strategy to `/api/backtest`. To let Gemini propose one research variant, use `/api/research` with `use_ai: true` or run:

```bash
python -m app.cli examples/ema.json --research --ai
```

The LLM returns JSON. Pydantic validates it against the DSL and the backend owns execution, risk and calculations. The AI research variant must preserve market, direction, and risk. No arbitrary generated code is executed. Provider integration was tested with mocked responses only; live credentials and model access remain to be tested.

## Real historical data

Replace the example `data` object with a UTC-aligned, end-exclusive window (epoch milliseconds):

```json
{"source":"binance","start_ms":1735689600000,"end_ms":1735862400000,"count":2000}
```

Use `bybit` instead to query its USDT linear market. These public adapters paginate historical OHLCV and reject missing or duplicate/irregular bars, incomplete coverage, and future end times. API availability varies by region. Failures are explicit; the engine never silently swaps in synthetic data. `inline` also accepts a `candles` list of timestamp/open/high/low/close/volume objects (timestamps are candle open time in UTC epoch milliseconds). A CSV/Parquet import pipeline is planned, not implemented.

Exchange API references: [Binance USD-M klines](https://developers.binance.com/docs/derivatives/usds-margined-futures/market-data/rest-api/Kline-Candlestick-Data), [Bybit V5 kline](https://bybit-exchange.github.io/docs/v5/market/kline), [Google Gen AI SDK](https://googleapis.github.io/python-genai/index.html).

## Architecture

```text
Natural language -> Gemini draft -> human review -> Pydantic DSL
                                            |
Public exchange / inline / seeded demo -> validated OHLCV
                                            |
                         causal indicators + price action events
                                            |
                         condition evaluator + sequence machine
                                            |
                         next-open trade simulator -> trade trace
                                            |
                         quantitative metrics / regime diagnostics
                                            |
                         bounded variant -> validation -> holdout
```

| Endpoint | Responsibility |
|---|---|
| GET /health | Local server status |
| GET /api/strategy/schema | Machine-readable DSL JSON schema |
| POST /api/strategy/validate | Validate strategy and event references |
| POST /api/strategy/parse | Gemini draft or clarification questions |
| POST /api/backtest | Execute a strategy on a selected dataset |
| POST /api/research | Compare a bounded variant, select on validation, report holdout |

## Research methodology

- Signals use completed candles only; execution is next candle open. Pivot events appear only after right-hand confirmation bars close. Sequence steps occur on distinct bars, and event references are immutable per setup.
- One position and one active setup; long or short direction is fixed per strategy. Position sizing caps notional at 1x equity, models fees/slippage and estimates stop-based loss, but gaps may cause greater loss. No margin engine, funding, borrowing, or liquidation model.
- When both target and stop are inside the same OHLC bar, stop wins. Gap through stop uses open, favorable target gaps use target. Final position closes at last candle close; equity is marked net of modeled costs.
- Metrics include trade count, net return, expectancy, win rate, profit factor, marked-equity drawdown, annualized Sharpe (zero risk-free rate, 365.25-day crypto calendar; not adjusted for serial correlation), fees, average R, and losing streak. Undefined ratios are null. Regimes use ADX(14) >=25 on the signal bar, a heuristic rather than ground truth.
- Research splits oldest-to-newest 60/20/20. Previous candles warm up indicators and structure; positions/setups are reset at each boundary. One candidate is proposed from development metrics only. Accept if validation has at least 10 trades, higher return and no larger drawdown than baseline. Only the selected strategy is evaluated on the final holdout. This is a demonstration gate, not proof of a trading edge. Repeated use of the same holdout invalidates its independence.

## Scope and limitations

This backend milestone has no frontend, authentication, database, persistent cache, SSE, live notifications or deployed service. It supports a single timeframe and a deliberately limited price-action DSL. Order blocks, arbitrary discretionary strategies, multi-timeframe execution, walk-forward and Monte Carlo are future extensions. SMC concepts have different trader definitions; see [DSL specification](docs/dsl.md). Real-market performance and provider connectivity have not been verified here. Never use simulated output as an investment recommendation.

See [DSL specification](docs/dsl.md) and automated tests for precise behavior.


## Submission release

See [release notes](docs/release/RELEASE_NOTES.md) and [project structure](docs/release/PROJECT_STRUCTURE.md).
