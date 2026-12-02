# QuantCritic AI — release guide

Engine v1.0.3 · Submission candidate

## Setup and local verification

Follow the [README](README.md) for fresh setup. The final Mac logs used Python 3.14 and Node.js 26.0.0. Keep local credentials in `backend/.env` only. Run the backend suite, frontend `npm test` and production build as documented. No new manual strategy tests are needed for the documentation release.

## Reproducibility and optional audits

From `backend/` with its environment active:

```bash
python -m app.cli examples/swing_advanced_2y_api.json --output swing_result.json
python -m app.execution_audit examples/swing_advanced_2y_api.json swing_result.json --output swing_ledger.json
python -m app.market_audit examples/swing_advanced_2y_api.json swing_result.json --output swing_market.json
```

Requires public historical data availability. A market audit may report `PARTIAL` for managed exits. The legacy swing example preserves earlier rule semantics; do not expect an identical trade count across different strategy definitions or versions.

For CLI/frontend parity, export **Save exact request** and **Save data** from the same run. Adjust paths below to your actual exports:

```bash
python -m app.cli ~/Downloads/quantcritic-request.json --output parity_cli.json
python -m app.compare_runs parity_cli.json ~/Downloads/quantcritic-backtest.json
```

A matching version, request, data fingerprint, trades and metrics establishes parity for that run, not independent proof of market correctness. Research CLI options are documented by `python -m app.research_analyst --help`.

## Publication gates

1. Commit the final documentation and ensure the working tree is clean.
2. Verify a fresh checkout with newly installed declared backend dependencies, `npm ci`, `npm test` and `npm run build`.
3. Inspect tracked filenames and run a secret scan. Check `.env.example` contains placeholders only. Exclude local outputs, caches, credentials and any private code. Initial regex scans are not comprehensive.
4. Preserve the existing `v1.0.3-rc.1` tag; create a new tag for the final validated commit. Do not move historical tags.
5. Create a repository with appropriate assessment access and publish only after review. Share repository access with authorized reviewers and record the demo using [the demo script](docs/DEMO_SCRIPT.md).

See [testing evidence](docs/TESTING.md) and [limitations](docs/LIMITATIONS.md). No remote repository or deployment is created by these documents.
