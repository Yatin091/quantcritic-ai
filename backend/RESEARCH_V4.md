# QuantCritic AI V0.4 — advanced research

Install from the existing V0.3.1 backend: `python /path/to/quantcritic-v0.4/install.py`. No new dependencies. Existing CLI and routes are retained. The installer backs up `app/main.py`; no candles or secrets are included in the patch.

## Quick checks

```bash
python -m pytest -q
python -m app.research_v4 examples/mtf_demo.json --experiments 3 --folds 3 --output mtf_v4_demo.json
python -m app.research_v4 examples/mtf_demo.json --ai --experiments 3 --folds 3 --output mtf_v4_ai_demo.json
python -m app.research_v4 examples/mtf_2y_api.json --ai --experiments 3 --folds 3 --simulations 1000 --output mtf_v4_real.json
```

Defaults: 3 hypotheses, 3 folds, 1000 simulations, 10 minimum trades, seed 42. Experiments 2–6; folds 2–5. Progress on stderr, summary on stdout, full JSON with `--output`. Without `--ai`, hypotheses are explicitly deterministic/offline. AI mode uses the existing Gemini configuration and bounded self-correction, with no silent offline fallback. AI proposes only a single additional filter per hypothesis (EMA/SMA/ADX/RSI/RANGE_POSITION); original entry is AND-preserved. No arbitrary code or changes to market, bias, sequence, risk, or execution. Existing timeframes and source rules still apply. Direct Binance requests fetch candles once per research run into RAM; no permanent candle files written in direct API mode. Optional local mode remains unchanged. A 5m two-year request is 210,240 candles; dozens of backtests can be CPU-intensive.

## HTTP API

Restart `python -m uvicorn app.main:app --reload --port 8000` and open `/docs`. POST `/api/research/advanced` with existing BacktestRequest fields plus `use_ai` (bool) and `options` (object). Example:

```bash
python - <<'PY'
import json
from pathlib import Path
p=json.loads(Path('examples/mtf_demo.json').read_text())
p.update(use_ai=False, options={'experiments':2,'folds':2,'simulations':100})
Path('/tmp/qc_v4_request.json').write_text(json.dumps(p))
PY
curl -s -X POST http://127.0.0.1:8000/api/research/advanced -H 'Content-Type: application/json' --data-binary @/tmp/qc_v4_request.json -o v4_api_result.json
```

## Methodology and limitations

- Initial 60% development is the only performance evidence shown to Gemini. Fixed hypotheses are evaluated on the next 20% validation. Ranking is descriptive; selection requires minimum trades, strictly higher net return and no greater drawdown than baseline. Relative improvement is not profitability.
- Expanding-window walk-forward uses development plus preceding validation windows to choose from the fixed hypothesis set. Each next validation fold is evaluated after choosing. It is a diagnostic of an adaptive policy, not a fresh independent test of the finally selected static strategy. No Gemini re-training inside folds.
- Cost stress re-runs selected strategy on validation with original costs, double fees, double slippage, and both doubled. Above existing schema cost caps is explicitly unsupported.
- Monte Carlo uses circular block bootstrap (block 5) of observed realized account returns, not candle-level returns; resampling is conditional, not a future forecast. Insufficient trades are reported; sampled drawdown is based on closed trades, not intrabar equity.
- Sensitivity tests neighboring filter threshold or moving-average period on validation. If no candidate is selected, it inspects the highest-return rejected candidate, identified in the report. Sensitivity results do not drive selection.
- Robustness score is an illustrative equally weighted 5-check validation checklist, not a calibrated probability. The final 20% is run once for the selected strategy, not used to select or tune. Historical periods examined in V0.2/V0.3 are already exposed; use fresh unseen periods for true final evidence. Funding costs are not modeled. No execution of live trades. The final narrative is deterministic; hypotheses and their rationales are AI-generated in AI mode.
