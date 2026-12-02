# QuantCritic AI

**AI Price Action & Quantitative Strategy Backtesting Agent**

Technical assessment submission · Engine v1.0.3 · Research-only application

QuantCritic turns natural-language cryptocurrency trading rules into a reviewable, validated strategy definition, executes those rules against historical candles, and critiques the results using quantitative evidence. The AI interprets rules and proposes bounded research hypotheses; deterministic software owns trade execution, accounting and performance calculations.

Built as an independent technical assessment project for the Booming Bulls Crypto & AI Team. No private trading-platform source code, exchange trading credentials or live orders are required.

## Why QuantCritic?

A strategy that sounds convincing is not necessarily profitable. QuantCritic separates interpretation from simulation and research so that users can inspect what was actually tested, understand losses and compare proposed changes without silently replacing the original strategy.

## Capabilities

| Layer | Supported capabilities |
| --- | --- |
| Interpretation | Local recognized rules and optional Gemini; structured JSON DSL, clarification questions, assumptions and approval |
| Quantitative rules | EMA/SMA, RSI, MACD, ADX, ATR, Bollinger Bands and other supported DSL indicators |
| Price action | Rule-based swing structure, liquidity sweep, CHoCH, FVG, order blocks and retests; definitions are explicit, not subjective chart reading |
| Market data | Historical Binance USD-M candles in the terminal; backend adapters also document Bybit, inline data and seeded synthetic fixtures |
| Execution | Long/short rules, completed-candle signals, next-open entry, multi-timeframe filters, scheduled entries and managed exits |
| Risk | Fixed risk and supported sizing modes, stop loss, risk/reward targets, partial exits, breakeven, profit lock, trailing stops, modeled costs |
| Critic | Metrics, regime diagnostics, bounded candidate research, chronological validation/holdout and supported robustness diagnostics |
| Evidence | Equity curve, trade chart, execution legs, stop history, exact request, dataset fingerprint, JSON and standalone HTML reports |

## Architecture

```mermaid
flowchart TD
  A[React research terminal] --> B[Local interpretation or Gemini]
  B --> C[Pydantic DSL and semantic checks]
  C --> D[Human review and approval]
  D --> E[Deterministic backtesting engine]
  F[Validated historical OHLCV] --> E
  E --> G[Trade ledger and metrics]
  G --> H[AI critic and bounded research]
  H --> I[Validation and holdout]
  G --> J[Charts and exportable reports]
  I --> J
```

## Run locally

Use Python 3.14 and Node.js 26.0.0 to match the final Mac verification environment, or a compatible environment satisfying the declared dependencies. Python 3.11+ and Node 20+ were documented for earlier versions; not every version was retested for this release. Install Python, Node.js and npm before starting. Commands below assume a fresh checkout on macOS/Linux.

### Backend (terminal 1)

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp -n .env.example .env
# Optional: edit .env with GEMINI_API_KEY and GEMINI_MODEL.
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Set a Gemini model available to your account. Keep credentials server-side and never commit `.env`. Recognized local rules and offline tests can run without an AI key; complex natural-language interpretation and AI research may require one. Public market data needs network access and exchange availability.

### Frontend (terminal 2, from repository root)

```bash
cd frontend
npm ci
npm run dev
```

Open <http://127.0.0.1:5173>. API health: <http://127.0.0.1:8000/health>. Swagger: <http://127.0.0.1:8000/docs>.

## Example workflow

Enter the following in the strategy builder:

> Trade BTCUSDT on 1h, both long and short. Buy when EMA 20 crosses above EMA 50 and RSI 14 is above 50; sell when EMA 20 crosses below EMA 50 and RSI 14 is below 50. Enter at the next candle open. Stop loss 1% from entry, take profit 3R, fixed risk 1% of initial capital, one open position at a time.

1. Inspect the generated rules and assumptions; resolve any clarification before approval.
2. Select a UTC historical window, initial capital, sizing and execution costs. Dates are end-exclusive. Use 4 bps fees and 2 bps slippage per fill as illustrative settings, not as an exchange fee quote.
3. Run the backtest, inspect trade evidence and download the exact request and report.
4. Open research and compare the original with proposed candidates. Review changes before approving a modified strategy.

### Reproducible offline example

From `backend/` with the environment activated:

```bash
python -m app.cli examples/ema.json --output ema_result.json
python -m app.cli examples/price_action.json --output price_action_result.json
python -m app.cli examples/ema.json --research --output research_result.json
```

The seeded demo is synthetic OHLCV, not actual BTC history. Offline research is not necessarily an LLM-generated proposal. For real-market examples see `backend/examples/` and `backend/examples/release_requests/`.

## API overview

| Method and route | Purpose |
| --- | --- |
| `GET /health` | Server availability |
| `GET /api/strategy/schema` | Machine-readable DSL |
| `POST /api/strategy/validate` | Validate strategy rules |
| `POST /api/strategy/parse` | Draft or clarify natural-language rules |
| `POST /api/backtest` | Historical simulation |
| `POST /api/research` | Strategy research and comparison |

See Swagger for actual request and response models and any additional endpoints.

## Verification

Developer's local release logs: **430 backend tests passed**, **8/8 frontend suites passed** (including 16 cost assertions), and TypeScript/Vite production build passed after formatting. The clean staging export passed backend tests with the existing Python environment and `npm ci`; the frontend runner was subsequently corrected and passed in the working repository. Final fresh-checkout verification with the corrected runner remains a release gate.

```bash
# From backend, with the environment activated
python -m pytest -q
# From frontend
npm test
npm run build
```

See [testing evidence](docs/TESTING.md) for scope and caveats.

## Documentation

- [System architecture](docs/ARCHITECTURE.md)
- [Technical assessment](docs/TECHNICAL_ASSESSMENT.md)
- [Testing and validation](docs/TESTING.md)
- [Limitations](docs/LIMITATIONS.md)
- [Strategy DSL](docs/dsl.md) and [JSON schema](docs/strategy.schema.json)
- [Release guide](RELEASE_GUIDE.md), [release notes](docs/release/RELEASE_NOTES.md) and [repository map](docs/release/PROJECT_STRUCTURE.md)

## Research disclaimer

Historical simulation is not a forecast or investment recommendation. Theoretical risk-per-trade sizing may exceed available capital and does not simulate margin, funding or liquidation. OHLC candles cannot establish intrabar tick order. Zero-cost runs are explicitly identified and should not be compared with cost-adjusted returns without qualification. QuantCritic does not place live trades.
