# QuantCritic AI — v0.9.7 release candidate

Natural-language crypto strategy backtesting and evidence-based strategy criticism. QuantCritic compiles natural-language rules into an allowlisted JSON strategy contract (DSL), then runs deterministic simulation over historical Binance USD-M USDT futures candles. The model proposes rules; it does not execute orders or calculate performance. No private trading-platform source code or exchange credentials are needed.

## Quick start

Python 3.11+ (tested here on 3.13; prior user runs on their Mac), Node.js 20+ and npm. In the project root:

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env # only for fresh installs; never overwrite an existing key
# Edit .env: GEMINI_API_KEY and GEMINI_MODEL (model available to your account)
python -m pytest -q
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

In a second terminal:

```bash
cd frontend
npm install
npm run build
npm run dev
```

Open http://127.0.0.1:5173. API health at http://127.0.0.1:8000/health, Swagger at `/docs`. A recognized local strategy does not require a Gemini call; complex requests may require Gemini. The UI runs real Binance history only. Network availability and symbol history must be checked on the target machine. Synthetic fixtures are retained for automated tests.

## Workflow

1. Build strategy using natural language (English/Hindi/Hinglish), review interpretation and assumptions, then approve.
2. Choose UTC dates and capital. The end date is exclusive; enter fees and slippage per fill in Advanced View. Backtest fetches real candles on demand.
3. Inspect closed trades, charts, partial exits, stop history and account risk. Save data or Full report (standalone HTML with all trade rows; browser Print / Save PDF).
4. Improve strategy using Low / Medium / High research. A variant is never silently substituted for the original. Review and approve before using changed rules.

```mermaid
flowchart TD
  A[User strategy] --> B[Local rules / approved memory / Gemini]
  B --> C[DSL and recognized-requirement checks]
  C --> D[Human approval]
  D --> E[Deterministic simulator]
  F[Public Binance OHLCV, in RAM] --> E
  E --> G[Trades, ledger, metrics and diagnostics]
  G --> H[Development-only hypotheses]
  H --> I[Validation selection]
  I --> J[Locked later-period holdout]
  J --> K[Trader summary and audit evidence]
```

## Release changes

- Explicit breakeven `trigger_mode: "close" | "touch"`. Both take effect at the next execution candle. Legacy strategies default to `close`. Touch mode detects the relevant favorable high/low of a completed bar, not tick timing. Stop-first remains the conservative rule when ordering is unknown. Breakeven is entry price, not guaranteed fee-adjusted zero loss.
- Explicit side-labelled EMA crossovers are audited for proper previous-equality semantics. The legacy two-comparison DSL remains valid when explicitly requested; the new advanced swing fixture uses canonical crossover operators. No-target placeholder values are ignored for semantic equivalence; existing serialized fields are retained for compatibility.
- Approved interpretation memory is versioned. Old database records are preserved but v0.9.6 entries are not automatically reused by v0.9.7. Approval and recognized-clause checks are required; these are not proof of complete natural-language understanding or model training.
- New reference EMA/SMA calculation uses scalar recurrence and independent completed UTC alignment. Managed fill/stop history checks validate recorded levels against market candles. This does not verify omitted signals, complete managed execution paths, all indicator formulas or SMC formation; managed audits return `PARTIAL` even if covered checks pass.
- Exact request and engine version included in CLI and visual JSON (inline candles intentionally not exported in request metadata). Compare both paths using `app.compare_runs`. A matching result is parity, not independent proof of correctness.
- High research reserves one experiment for an optional development-only follow-up to a candidate with adequate development trades, relative return improvement and no higher drawdown; falls back to a screened candidate if not justified. All candidates locked before validation; no holdout feedback. Generic managed/timed exit mutations supplement price-action mutations and indicator filters. Budget remains at most six variants in High. The follow-up is deterministic, not unrestricted autonomous Gemini optimization.
- Standalone backtest HTML includes all trades, dates, partial fills, stops, costs, exact request and dataset fingerprint. No fixed final target displayed explicitly. Equity color follows outcome; browser workspace print remains a summary.

## Reproduce and audit the advanced swing case

```bash
cd backend
source .venv/bin/activate
python -m app.cli examples/swing_advanced_2y_api.json --output swing_v097.json
python -m app.execution_audit examples/swing_advanced_2y_api.json swing_v097.json --output swing_ledger_v097.json
python -m app.market_audit examples/swing_advanced_2y_api.json swing_v097.json --output swing_market_v097.json
```

`market_audit` re-fetches the original data in RAM and compares fingerprints. `PARTIAL` with zero failed checks is expected for managed exits, not a full execution certification. The new request uses touch breakeven and canonical crossover, so the previous 29-trade result is not an expected golden result. `swing_advanced_legacy_2y_api.json` preserves the exact v0.9.6 rules for comparison. Dates: 25 Nov 2024 to 25 Nov 2026 exclusive, 4380 4h bars, $10,000, 4 bps fee and 2 bps slip per fill.

For CLI/frontend parity, use **Save exact request** and **Save data** on the same new backtest. From backend (adjust paths if needed):

```bash
python -m app.cli ~/Downloads/quantcritic-request.json --output parity_cli.json
python -m app.compare_runs parity_cli.json ~/Downloads/quantcritic-backtest.json
```

Expected `PASS` only with matching engine version, request, dataset, all trades and metrics. Old exports without request/version are partial. The UI downsampled equity preview is intentionally excluded.

High research example:

```bash
python -m app.research_analyst examples/swing_advanced_2y_api.json --ai --experiments 6 --folds 5 --simulations 5000 --min-trades 20 --output swing_research_v097.json --html swing_research_v097.html
```

## Methodology / limitations

Signals use completed candles, entries at next open. Position size is limited by modeled stop loss, fees, slippage and account notional (at most 1x). Gaps may exceed intended risk. Fixed price distances, ticks and explicit pip sizes are distinct. Multi-timeframe indicators use completed UTC buckets. EMA warm-up starts at the supplied dataset start; early periods may have no signal. One position, one active sequence per direction. Finite setup expiry; no persistent multi-zone portfolio. No futures funding, real exchange order execution, unrestricted arbitrary code, arbitrary subjective chart patterns, full tick chronology, simultaneous positions, or general lot-size rounding in the unscheduled engine. Cap 250,000 execution candles per run; 2 years of 1m bars exceeds the cap. Real Binance history is fetched on demand; no permanent candle storage in UI runs. Research results/approved strategy mappings may be stored as local summaries, not model weights. Research uses chronological 60/20/20, validation selection, later holdout, cost stress, walk-forward diagnostics, conditional bootstrap and supported sensitivity. Previously inspected dates are not virgin holdout; small samples remain inconclusive. No profitability guarantee.

## Verification and submission

- Reconstructed v0.9.7: 285 tests passed, 1 optional skipped, as of packaging. TypeScript utility compilation and frontend chart/report tests passed. Full frontend build blocked by unavailable React/Vite dependencies in packaging environment. Live Binance/Gemini acceptance of the new patch remains to be run on the target Mac.
- The user's v0.9.6 Mac run had 275 tests passing; the prior swing export ledger passed 759 checks (29 trades, zero failures). This is not a market-data audit.
- Run the final acceptance matrix: scalp, swing, OB; mismatched/unsupported prompt must clarify; local recognized prompt without Gemini; one new complex Gemini prompt; exact CLI/UI parity; complete HTML report and print; live audit with fingerprint; fresh installation in a separate checkout.
- Before publishing: inspect `git status` and `.gitignore`; exclude `.env`, `.venv/`, `node_modules/`, `dist/`, `__pycache__/`, `.pytest_cache/`, `.quantcritic/`, candle caches, local exports and backup folders. Include `.env.example` with empty key, app code, tests, examples, dependencies and documentation only. Do not push secrets or any private product code. Verify a fresh clone. No remote repository is created by this patch.
