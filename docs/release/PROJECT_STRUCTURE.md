# Repository organization

The existing import layout is intentionally preserved to protect the tested engine. Formatting improves readability without relocating runtime modules.

```text
quantcritic-final/
├── backend/
│   ├── app/
│   │   ├── main.py                 # FastAPI entry point
│   │   ├── schemas.py              # Strategy and request models
│   │   ├── agent.py                # Strategy interpretation
│   │   ├── semantic_audit.py       # Recognized-rule checks
│   │   ├── backtester.py           # Historical execution
│   │   ├── multitimeframe.py       # Higher-timeframe alignment
│   │   ├── price_action.py         # Price-action events
│   │   ├── exit_management.py      # Managed exits
│   │   ├── position_sizing.py      # Risk sizing
│   │   ├── analytics.py            # Metrics and diagnostics
│   │   ├── research_v4.py          # Bounded research
│   │   └── ...                     # Supporting runtime modules
│   ├── benchmarks/
│   ├── examples/release_requests/ # Historical and corrected requests
│   ├── tests/                     # Regression suite
│   ├── requirements.txt
│   └── .env.example
├── frontend/
│   ├── src/                       # React terminal and chart/report utilities
│   │   ├── main.tsx
│   │   ├── api.ts
│   │   ├── runSettings.ts
│   │   ├── BacktestReport.ts
│   │   ├── ResearchReview.tsx
│   │   ├── StrategyRules.tsx
│   │   ├── PositionSizing.tsx
│   │   └── ...
│   ├── tests/run-all.cjs           # Unified npm test runner
│   ├── package.json
│   └── package-lock.json
├── docs/                         # Architecture, DSL and release evidence
├── README.md
├── RELEASE_GUIDE.md
└── .gitignore
```

See [architecture](../ARCHITECTURE.md) for responsibilities. Root-level generated backend JSON/HTML exports are local only; nested examples and benchmark fixtures are retained. Python and frontend source formatting used Ruff 0.17.6 and Prettier 3.6.2 respectively in the developer's environment. The frozen historical snapshot is retained in Git.
