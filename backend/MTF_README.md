# QuantCritic V0.3 — Multi-timeframe research

Install from `quantcritic/backend`: `python /path/to/quantcritic-v0.3/install.py`.
The installer checks known V0.2 file hashes, backs up changed files outside the repo, and refuses unexpected local changes. No new dependencies. Existing `.env`, direct Binance adapter, and optional cache remain unchanged.

## Run

```bash
python -m pytest -q
python -m app.cli examples/mtf_demo.json --output mtf_demo_result.json
python -m app.cli examples/mtf_2y_api.json --output mtf_2y_api_result.json
python -m app.cli examples/mtf_2y_api.json --research --ai --output mtf_2y_api_research.json
```

`mtf_2y_api.json` requests BTCUSDT USDT-M perpetual 5m data directly from Binance for 2024-11-25 to 2026-11-25 (UTC, exclusive), 210,240 candles. The existing paginated adapter makes 421 requests at 500 candles per page. No candle files are read or written by direct mode. Higher intervals are aggregated in memory; JSON output contains backtest trades/equity, not raw candles. The direct API and Gemini calls require connectivity. No fallback to synthetic data. The existing 250,000-candle cap still applies: full 2-year 1m backtests are not supported. The existing legacy API rate-limit handling is unchanged; retry if exchange requests fail. Use source `binance` explicitly for real data; demo remains the default for backwards compatibility. Cache mode remains optional.

## DSL additions (version 1.0 remains compatible)

- `market.timeframe`: execution interval, smallest in strategy. `indicators[].timeframe`, `sequence[].timeframe`: optional equal/higher interval; null inherits execution interval. Higher durations must divide into whole numbers of execution bars. Existing single-timeframe strategies behave as before.
- `bias`: optional condition group, required on every execution candle close before advancing a setup; false or unavailable resets the sequence. `entry` is evaluated when the sequence completes. A bias becoming available at the same close as the first event may allow that event. Conditions may refer to indicator IDs. An HTF value becomes visible only on its close, then stays constant until the next closed HTF bar. Crossovers compare successive execution-close samples. No partial higher-timeframe buckets are used.
- Event stages use fresh closes only, strictly increasing confirmation timestamps. `within_bars` counts the next stage's own timeframe close boundaries after the previous confirmation. First event has no preceding expiry. Invalidation checks execution closes while a setup is pending. Fill is at next execution bar open; stop/target use execution bar OHLC with conservative stop-first ambiguous fills. Signal and event confirmation timestamps are reported in MTF trades.
- `STRUCTURE_BIAS`: +1 after bullish BOS/CHoCH, -1 after bearish BOS/CHoCH, unavailable before a break. Uses confirmed pivots and existing break-based trend semantics, not a separate HH/HL trend classifier.
- `RANGE_POSITION`: (close - latest confirmed swing low)/(latest confirmed swing high - low), unavailable without valid anchors; <0.5 discount, >0.5 premium; may fall outside [0,1]. Indicator `period` does not control these structure indicators; root `swing_length` does.
- `order_block`: at BOS/CHoCH, last opposite-body candle among 10 preceding candles; zone is full wick range. This is one explicit research definition, not universal ICT order-block semantics. Outputs `zone`; retest via `$id.zone`.
- `equal_highs` (bearish) / `equal_lows` (bullish): consecutive confirmed pivots within 0.1% of previous price, output midpoint `level`.
- `displacement`: directional candle body >=1.5x mean absolute body of preceding 14 candles; output `low`,`high`. Definitions are fixed for this version. Clarify if other definitions are requested.
- ATR stop requires the first ATR indicator to be on execution timeframe.
- MTF trade `entry_evidence` contains finite indicator and OHLCV values at signal close; event contexts contain `timeframe`, opening timestamp and `close_timestamp`. Not a full rejected-setup audit trail.

## Research

Gemini parser uses updated rules and existing bounded self-correction. Critic may change entry and indicator definitions but must preserve sequence, risk, market, direction, bias and bias indicators. Relative selection logic is unchanged, with additional `selection.verdict`: `INSUFFICIENT_DATA` (selected validation or holdout <10 trades), `NO_VALIDATED_EDGE` (non-positive validation or holdout return), `POSITIVE_IN_TESTS_NOT_PROVEN` otherwise. None proves real trading profitability. Funding costs remain unmodeled. Existing holdout has already been examined; use a fresh final dataset for independent evidence. Demo and mocked tests are not live exchange/LLM verification.

See FastAPI `/docs` and `/api/strategy/schema` for updated schema. To regenerate repository schema documentation from the backend directory:

```bash
python -c 'import json; from app.schemas import Strategy; print(json.dumps(Strategy.model_json_schema(),indent=2))' > ../docs/strategy.schema.json
```
