# Repository organization

The original import layout is intentionally preserved to avoid breaking the working application. New concerns are separated into independent modules instead of moving unrelated files solely for appearance.

```
quantcritic-final/
├── backend/
│   ├── app/                  # API, schemas, strategy parser, execution engine, research
│   │   ├── analytics.py      # Metrics and deterministic diagnostics
│   │   ├── agent.py          # AI strategy interpretation
│   │   ├── backtester.py     # Historical execution
│   │   ├── schemas.py        # Validated DSL and request models
│   │   └── main.py           # Application entry point
│   ├── examples/
│   │   └── release_requests/ # Historical and explicitly corrected requests
│   ├── tests/                # Existing regression suite plus fee diagnostic cases
│   └── .env.example          # Empty credential template
├── frontend/
│   ├── src/
│   │   ├── main.tsx          # Existing UI orchestration
│   │   ├── runSettings.ts    # Explicit prompt costs, validation, display
│   │   ├── BacktestReport.ts # Historical report generation
│   │   ├── ResearchReview.tsx
│   │   ├── StrategyRules.tsx
│   │   ├── PositionSizing.tsx
│   │   └── ...               # Other installed components retained
│   └── tests/                # Existing UI logic tests plus cost regression
├── docs/release/             # Release notes and structure
├── README.md
└── .gitignore
```

## Local build and single automated release check

Activate the original installed virtual environment while running from the new backend (or create a fresh environment and install the project's declared dependencies). Copy local `.env` only to run the app, never to publish. The finalizer intentionally does not include any original `.env`.

```bash
cd ~/Downloads/quantcritic-final/backend
source ~/Downloads/quantcritic/backend/.venv/bin/activate
# Optional, only for local Gemini use:
cp ~/Downloads/quantcritic/backend/.env .env
python -m pytest -q
python -m uvicorn app.main:app --port 8000
```

In a separate terminal:

```bash
cd ~/Downloads/quantcritic-final/frontend
npm ci
node tests/run-settings.cjs
npm run build
npm run dev
```

If the project has no lockfile, use its existing documented install command instead of `npm ci`. Stop the original running servers first. Use the existing project model configuration, not a guessed Gemini model. Any failing existing test/build is a release blocker; do not claim all checks passed until they actually do.

## Formatting (optional, on the new release copy only)

For consistent readability across all Python and frontend files, use standard formatters. Install the tools only if desired; these are development tools, not runtime dependencies. Do not move files or alter imports arbitrarily.

```bash
cd ~/Downloads/quantcritic-final/backend
python -m pip install black
python -m black app tests
cd ../frontend
npm exec --yes --package=prettier@3.6.2 -- prettier --write 'src/**/*.{ts,tsx,css,json}'
```

Then run the local automated check/build. Formatting is optional and not applied in the chat environment. The finalizer's exact source anchors are designed for the pre-format installed 1.0.3 source.
