# QuantCritic AI

### AI Price Action & Quantitative Strategy Backtesting Agent

![Release](https://img.shields.io/badge/Release-v1.0.4-blue)
![Python](https://img.shields.io/badge/Python-Backend-3776AB)
![FastAPI](https://img.shields.io/badge/FastAPI-API-009688)
![React](https://img.shields.io/badge/React-Frontend-61DAFB)
![TypeScript](https://img.shields.io/badge/TypeScript-3178C6)
![Gemini](https://img.shields.io/badge/AI-Google%20Gemini-4285F4)
![Tests](https://img.shields.io/badge/Backend%20Tests-433%20Passed-success)
![Status](https://img.shields.io/badge/Status-Research%20Prototype-success)

**QuantCritic AI** is an intelligent cryptocurrency strategy research platform that converts natural-language trading ideas into structured trading rules, executes historical backtests, identifies strategy weaknesses, and evaluates potential improvements using artificial intelligence and quantitative evidence.

> AI interprets the strategy. Deterministic software executes the rules. Quantitative evidence evaluates the performance.

Developed independently for the **Booming Bulls Crypto & AI Team Technical Assessment — Option 6: AI Strategy Backtesting & Critic Agent.**

### Project Links

- [Demonstration Video](https://drive.google.com/file/d/1-Rm9qCVGgAFxRDQqELMDqqcKWYjN1l2t/view?usp=sharing)
- [GitHub Repository](https://github.com/Yatin091/quantcritic-ai)
- [Release v1.0.4](https://github.com/Yatin091/quantcritic-ai/tree/v1.0.4)

---

## Overview

Developing a trading strategy is relatively easy. Determining whether that strategy has a genuine statistical edge is considerably more challenging.

QuantCritic AI addresses this problem by combining:

- Natural-language strategy interpretation
- Deterministic historical backtesting
- Advanced Price Action and Smart Money Concepts
- Quantitative performance analysis
- Intelligent risk management
- AI-powered strategy research
- Historical robustness evaluation

Unlike systems that rely entirely on AI-generated trading decisions, QuantCritic separates artificial intelligence from trade execution and financial calculations.

AI interprets trading rules and proposes research hypotheses, while a deterministic engine handles execution, accounting, validation and performance measurement.

---

## Key Features

### 1. AI Strategy Builder

Define trading strategies using simple natural-language instructions.

- Local rule recognition
- Google Gemini integration
- Structured JSON Strategy DSL
- Strategy validation
- Clarification questions
- Explicit assumptions
- Human review and approval
- Machine-readable strategy definitions

### 2. Quantitative Strategy Backtesting

Build and evaluate indicator-based cryptocurrency strategies.

Supported indicators include:

- EMA — Exponential Moving Average
- SMA — Simple Moving Average
- RSI — Relative Strength Index
- MACD — Moving Average Convergence Divergence
- ADX — Average Directional Index
- ATR — Average True Range
- Bollinger Bands
- Additional supported DSL indicators

### 3. Advanced Price Action & SMC Engine

QuantCritic supports explicit, rule-based implementations of advanced market structure concepts.

- Swing Highs and Swing Lows
- Liquidity Sweeps
- Change of Character (CHoCH)
- Break of Structure (BOS)
- Fair Value Gaps (FVG)
- Order Blocks
- Zone Retests
- Sequential Event Detection
- Multi-Timeframe Confirmation
- Setup Invalidation

Price action concepts are implemented through defined algorithmic conditions rather than subjective chart interpretation.

### 4. Advanced Risk Management

- Fixed risk-per-trade sizing
- Capital-based position sizing
- Stop-loss management
- Risk-to-reward targets
- ATR-based stop loss
- Partial profit booking
- Breakeven management
- Profit locking
- Trailing stops
- Maximum holding duration
- Trading fees and slippage modeling

### 5. AI Strategy Critic & Research Agent

The research agent analyzes strategy performance and proposes bounded, testable improvements.

- Strategy weakness identification
- Market regime analysis
- Performance diagnostics
- AI-generated research hypotheses
- Strategy candidate comparison
- Development and validation testing
- Final holdout evaluation
- Evidence-based improvement verdicts

AI-generated suggestions are not automatically considered successful.

Every proposed strategy is evaluated using the deterministic backtesting engine before its performance is assessed.

### 6. Strategy Robustness Analysis

- Chronological dataset splitting
- Walk-forward analysis
- Monte Carlo simulation
- Drawdown analysis
- Execution-cost sensitivity
- Supported parameter sensitivity diagnostics
- Historical performance stability evaluation

These tools help identify potential weaknesses and overfitting risks without guaranteeing future performance.

### 7. Interactive Research Terminal

- Interactive candlestick charts
- Trade entry and exit visualization
- Equity curves
- Performance metrics
- Complete trade journal
- Execution leg inspection
- Stop-loss history
- Strategy comparison
- Risk Check dashboard
- JSON report export
- Standalone HTML report export

---

## System Architecture

```mermaid
flowchart TD

    A[User Trading Strategy] --> B[Natural Language Interpretation]

    B --> C[Local Parser or Gemini AI]

    C --> D[Structured Strategy DSL]

    D --> E[Schema and Semantic Validation]

    E --> F[Human Review and Approval]

    F --> G[Deterministic Backtesting Engine]

    H[Historical Market Data] --> I[Market Data Validation]

    I --> G

    G --> J[Trade Execution and Risk Management]

    J --> K[Performance Analytics]

    K --> L[AI Strategy Critic]

    L --> M[Research Hypotheses]

    M --> N[Development Testing]

    N --> O[Validation Testing]

    O --> P[Final Holdout Evaluation]

    P --> Q[Robustness Analysis]

    K --> R[Interactive Dashboard and Reports]

    Q --> R
```

### Architecture Principles

| Principle | Implementation |
| --- | --- |
| Separation of concerns | AI interpretation is independent of deterministic execution |
| Human control | Generated strategy rules can be reviewed before execution |
| Reproducibility | Exact strategy requests and dataset fingerprints |
| Execution integrity | Completed-candle signals and next-open execution |
| Research integrity | Chronological development, validation and holdout periods |
| Transparency | Trade-level evidence, metrics and explicit assumptions |
| Security | Server-side credentials and environment-based configuration |

---

## Technology Stack

| Component | Technology |
| --- | --- |
| Frontend | React, TypeScript, Vite |
| Backend | Python, FastAPI |
| Data Validation | Pydantic |
| Quantitative Computation | NumPy, Pandas |
| Artificial Intelligence | Google Gemini API |
| Historical Market Data | Binance USD-M |
| Strategy Definition | Custom JSON DSL |
| Backend Testing | Pytest |
| Frontend Testing | Automated test suites |
| API Documentation | Swagger / OpenAPI |
| Version Control | Git and GitHub |

Backend market-data workflows also document support for Bybit, inline data and seeded synthetic fixtures.

---

## Getting Started

### Prerequisites

Ensure the following are installed:

- Git
- Python
- Node.js
- npm

The release verification environment used:

- Python 3.14
- Node.js 26.0.0

Earlier documentation specified Python 3.11+ and Node.js 20+. Compatible versions may work, but not every version has been independently retested.

Internet access is required for historical exchange data and optional Gemini integration.

The following installation commands are intended for macOS and Linux.

### Step 1 — Clone the Repository

```bash
git clone https://github.com/Yatin091/quantcritic-ai.git

cd quantcritic-ai
```

### Step 2 — Configure the Backend

Open a terminal:

```bash
cd backend

python3 -m venv .venv

source .venv/bin/activate

python -m pip install -r requirements.txt
```

Create the environment configuration:

```bash
cp -n .env.example .env
```

### Step 3 — Configure Gemini AI

Obtain a Gemini API key from:

https://aistudio.google.com/apikey

Open the `backend/.env` file and configure:

```env
GEMINI_API_KEY=your_gemini_api_key
GEMINI_MODEL=gemini-3.1-flash-lite
```

The model above was used during development. If it is unavailable to your account, configure an available compatible Gemini model.

For security reasons, API credentials are not included in the repository.

Never commit your `.env` file or expose private API credentials.

### Step 4 — Start the Backend

```bash
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

### Step 5 — Start the Frontend

Open a second terminal from the repository root:

```bash
cd frontend

npm ci

npm run dev
```

### Step 6 — Open QuantCritic AI

| Service | URL |
| --- | --- |
| Research Terminal | http://127.0.0.1:5173 |
| Backend API | http://127.0.0.1:8000 |
| API Health Check | http://127.0.0.1:8000/health |
| Swagger Documentation | http://127.0.0.1:8000/docs |

---

## Running Without a Gemini API Key

QuantCritic's core backtesting engine is independent of the language model.

| Feature | Gemini API Key Required |
| --- | --- |
| Research Terminal | No |
| Recognized Local Strategy Rules | No |
| Structured Strategy Execution | No |
| Historical Backtesting | No |
| Quantitative Indicators | No |
| Price Action Engine | No |
| Risk Management | No |
| Performance Analytics | No |
| Offline Automated Tests | No |
| Offline Research Workflows | No |
| Gemini-Powered Strategy Interpretation | Yes |
| Gemini-Powered Strategy Research | Yes |

Complex natural-language strategies may require Gemini for interpretation.

Real-market backtesting requires network connectivity and exchange data availability.

---

## Example Strategies

### Example 1 — Quantitative EMA Strategy

Enter the following strategy into the strategy builder:

```text
Trade BTCUSDT on the 1-hour timeframe.

Allow both long and short trades.

Enter long when EMA 20 crosses above EMA 50
and RSI 14 is above 50.

Enter short when EMA 20 crosses below EMA 50
and RSI 14 is below 50.

Enter at the next candle open.

Use a 1% stop loss and a 3R take profit.

Risk 1% of initial capital per trade.

Allow only one open position at a time.
```

### Example 2 — Liquidity Sweep + CHoCH + FVG

```text
Trade BTCUSDT on the 15-minute timeframe.

Long only.

Detect a sell-side liquidity sweep using swing length 5.

Wait for bullish CHoCH within 10 candles.

Wait for a bullish Fair Value Gap within 5 candles.

Wait for an FVG retest with bullish candle
confirmation within 20 candles.

Enter at the next candle open.

Place the stop loss 0.1% below the swept low.

Target 3R.

Risk 1% of account equity.

Cancel the setup if price closes below the swept low.

Use no leverage.
```

Always review the interpreted strategy, assumptions, position-sizing mode and execution rules before approval.

### Backtesting Workflow

1. Enter a trading strategy.
2. Review the generated strategy definition.
3. Resolve clarification questions.
4. Approve the trading rules.
5. Configure historical dates and initial capital.
6. Configure trading fees and slippage.
7. Execute the backtest.
8. Review performance and individual trades.
9. Run AI strategy research.
10. Export the research results.

Historical dates use UTC and end-exclusive windows.

Illustrative execution costs:

- Trading fees: 4 basis points per fill
- Slippage: 2 basis points per fill

These are example research assumptions, not actual exchange fee quotations.

---

## AI Research Workflow

```mermaid
flowchart TD

    A[Original Strategy] --> B[Baseline Backtest]

    B --> C[Performance Diagnostics]

    C --> D[AI Research Hypotheses]

    D --> E[Candidate Strategies]

    E --> F[Development Dataset]

    F --> G[Validation Dataset]

    G --> H{Meets Selection Criteria?}

    H -->|Yes| I[Selected Candidate]

    H -->|No| J[Retain Original Strategy]

    I --> K[Final Holdout Evaluation]

    J --> K

    K --> L[Research Verdict and Evidence]
```

### Research Dataset Separation

| Dataset | Purpose |
| --- | --- |
| Development | Evaluate research hypotheses and candidate changes |
| Validation | Compare candidates and apply selection criteria |
| Holdout | Evaluate the selected strategy using unseen historical data |

A strategy improvement on the validation dataset does not automatically establish an improvement on the final holdout dataset.

QuantCritic can explicitly report that a proposed improvement was not confirmed.

This separation reduces the risk of presenting optimized historical results as reliable future performance.

---

## Performance Analytics

QuantCritic provides a detailed evaluation of strategy performance through metrics including:

| Metric | Description |
| --- | --- |
| Net Profit | Total modeled profit or loss after configured costs |
| Net Return | Percentage change in account equity |
| Win Rate | Percentage of profitable closed trades |
| Profit Factor | Gross profit divided by gross loss magnitude |
| Maximum Drawdown | Largest modeled peak-to-trough equity decline |
| Expectancy | Average profit or loss per trade |
| Sharpe Ratio | Risk-adjusted performance under the engine's calculation assumptions |
| Average R-Multiple | Average return relative to initial trade risk |
| Trade Count | Total completed trades |
| Losing Streak | Maximum consecutive losing trades |
| Execution Costs | Modeled trading fees and slippage |
| Regime Analysis | Performance across supported market classifications |

---

## Reproducible Offline Examples

Activate the backend virtual environment and execute:

### Quantitative Backtest

```bash
python -m app.cli examples/ema.json \
  --output ema_result.json
```

### Price Action Backtest

```bash
python -m app.cli examples/price_action.json \
  --output price_action_result.json
```

### Offline Strategy Research

```bash
python -m app.cli examples/ema.json \
  --research \
  --output research_result.json
```

### Gemini-Powered Strategy Research

```bash
python -m app.cli examples/ema.json \
  --research \
  --ai \
  --output ai_research_result.json
```

The seeded offline examples use synthetic OHLCV data and should not be interpreted as actual Bitcoin market performance.

Additional example requests are available in:

- [`backend/examples/`](backend/examples/)
- [`backend/examples/release_requests/`](backend/examples/release_requests/)

---

## API Reference

| Method | Endpoint | Description |
| --- | --- | --- |
| GET | `/health` | Backend health and availability |
| GET | `/api/strategy/schema` | Retrieve Strategy DSL schema |
| POST | `/api/strategy/validate` | Validate structured strategy |
| POST | `/api/strategy/parse` | Interpret natural-language strategy |
| POST | `/api/backtest` | Execute historical backtest |
| POST | `/api/research` | Evaluate strategy research candidates |

Interactive API documentation:

```text
http://127.0.0.1:8000/docs
```

Refer to Swagger for complete request schemas, response models and additional endpoints.

---

## Project Structure

```text
quantcritic-ai/
│
├── backend/
│   ├── app/
│   ├── benchmarks/
│   ├── examples/
│   │   └── release_requests/
│   ├── tests/
│   ├── .env.example
│   └── requirements.txt
│
├── frontend/
│   ├── src/
│   ├── tests/
│   ├── package.json
│   ├── package-lock.json
│   ├── tsconfig.json
│   └── vite.config.ts
│
├── docs/
│   ├── ARCHITECTURE.md
│   ├── TECHNICAL_ASSESSMENT.md
│   ├── TESTING.md
│   ├── LIMITATIONS.md
│   ├── DEMO_SCRIPT.md
│   ├── dsl.md
│   ├── strategy.schema.json
│   └── release/
│       ├── PROJECT_STRUCTURE.md
│       └── RELEASE_NOTES.md
│
├── .gitignore
├── README.md
└── RELEASE_GUIDE.md
```

For the detailed repository structure, refer to the
[Project Structure Documentation](docs/release/PROJECT_STRUCTURE.md).

---

## Testing & Quality Assurance

Latest developer verification for release `v1.0.4`.

| Verification | Result |
| --- | --- |
| Backend Automated Tests | 433 Passed |
| Frontend Automated Test Suites | 8/8 Passed |
| Execution Cost Assertions | 16 Passed |
| TypeScript Compilation | Passed |
| Vite Production Build | Passed |
| Gemini Research Integration | Verified |
| Manual TradingView Verification | Completed by Developer |

The previous `v1.0.3` release passed fresh exported-checkout installation, backend testing, frontend testing and production build verification.

The `v1.0.4` serialization hotfix was subsequently tested in the working repository. A separate fresh-checkout verification was not repeated for this hotfix.

These results represent developer verification rather than independent certification.

### Run Backend Tests

```bash
cd backend

source .venv/bin/activate

python -m pytest -q
```

### Run Frontend Tests

```bash
cd frontend

npm test
```

### Production Build

```bash
npm run build
```

---

## Security

QuantCritic follows environment-based credential management.

- Private API credentials are excluded from GitHub.
- Gemini requests are handled through the backend.
- The core execution engine does not require exchange trading credentials.
- No real-money orders are submitted.
- No private trading-platform source code is required.
- Environment variables are documented through `.env.example`.

QuantCritic is a research prototype and should not be exposed as an unrestricted public API without appropriate authentication, authorization, rate limiting and deployment safeguards.

---

## Documentation

| Document | Description |
| --- | --- |
| [System Architecture](docs/ARCHITECTURE.md) | Technical architecture and design decisions |
| [Technical Assessment](docs/TECHNICAL_ASSESSMENT.md) | Project scope and assessment implementation |
| [Testing & Validation](docs/TESTING.md) | Testing methodology and verification evidence |
| [Known Limitations](docs/LIMITATIONS.md) | Research and execution limitations |
| [Strategy DSL](docs/dsl.md) | Strategy definition language documentation |
| [JSON Schema](docs/strategy.schema.json) | Machine-readable strategy specification |
| [Release Guide](RELEASE_GUIDE.md) | Release preparation and verification |
| [Release Notes](docs/release/RELEASE_NOTES.md) | Version history |
| [Project Structure](docs/release/PROJECT_STRUCTURE.md) | Repository organization |
| [Demo Script](docs/DEMO_SCRIPT.md) | Application demonstration workflow |

---

## Current Release

| Component | Version |
| --- | --- |
| Project Release | v1.0.4 |
| Backtesting Engine | v1.0.3 |
| Application Type | Research Prototype |
| Trading Mode | Historical Simulation |
| AI Integration | Google Gemini |
| Live Order Execution | Not Supported |

Latest release:

[QuantCritic AI v1.0.4](https://github.com/Yatin091/quantcritic-ai/tree/v1.0.4)

---

## Research Limitations

QuantCritic is designed for historical strategy research rather than live trading.

Important considerations:

- Historical performance does not guarantee future results.
- OHLC candles do not establish the exact intrabar tick sequence.
- Theoretical risk-per-trade sizing may exceed available capital.
- Margin, funding and liquidation are not simulated in theoretical sizing mode.
- Zero-cost backtests should not be interpreted as realistic execution results.
- Multiplying zero execution costs does not provide a meaningful cost stress test.
- Historical robustness diagnostics do not guarantee future profitability.
- AI-generated suggestions may fail validation or final holdout evaluation.
- Exchange data availability and Gemini API availability depend on external services.

For additional information, refer to the
[Known Limitations Documentation](docs/LIMITATIONS.md).

---

## Author

**Yatin Kalra**

Developer — QuantCritic AI

Independent technical assessment project developed for the
**Booming Bulls Crypto & AI Team**.

[GitHub Profile](https://github.com/Yatin091)

---

## Disclaimer

QuantCritic AI is an educational and quantitative research application.

It does not provide investment recommendations, guarantee profitable trading strategies, execute live orders or manage real-money positions.

All backtesting results should be interpreted in the context of the selected historical dataset, execution assumptions, position-sizing methodology and documented limitations.

---

<div align="center">

### QuantCritic AI

**Define. Backtest. Analyze. Critique. Improve.**

*Turning trading ideas into testable quantitative research.*

</div>
