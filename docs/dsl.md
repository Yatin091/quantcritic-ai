# Strategy DSL v1.0

Authoritative schema: `backend/app/schemas.py`, also exposed at `/api/strategy/schema`. Unknown keys are rejected. See `backend/examples/` for valid requests. This contract is a constrained JSON language, not executable Python or Pine Script.

## Conditions

`entry` is a recursive group: `mode` is `all`, `any`, or `not` (exactly one child). Leaves use `left`, `operator`, `right`; operands are declared indicator IDs or `open/high/low/close/volume`, with a numeric constant also allowed on the right. Supported operators: greater_than, less_than, equal_to, greater_or_equal, less_or_equal, crosses_above, crosses_below. Cross above is previous A <= B and current A > B; cross below reverses it. Missing/warm-up values propagate unknown and cannot trigger a trade. `entry` is evaluated on sequence completion if both are specified. Indicators: EMA (recursive pandas EWM initialized from first close), SMA, RSI (Wilder), ATR (Wilder), ADX (Wilder), MACD (EMA difference; `.signal` and `.histogram` also available).

## Sequential events

`sequence` contains ordered steps with unique `id`, `event`, `direction`, `within_bars`, and optional reference/tolerance/confirmation. `swing_length` is global. Steps must occur on different candles; first step waits indefinitely, later steps expire when elapsed bars exceed `within_bars`. Only one setup is active. A failed or expired setup resets and may start again on the current bar. An optional invalidation checks a captured numeric reference on candle close. On completion the sequence resets; the strategy enters only when entry conditions also pass.

| Event | Definition | Outputs |
|---|---|---|
| swing_high / swing_low | Strict extremum against n bars on each side, observable after n right bars close. Equal highs/lows do not qualify. | level |
| liquidity_sweep | Bullish: low strictly below previous known swing low, close strictly above it. Bearish inverse. This is an OHLC proxy, not direct order-book liquidity. | low, high, level |
| breakout | First candle close through last confirmed swing level (once per pivot). | level |
| bos | Breakout in same direction as last break or first break of unknown trend. | level |
| choch | Breakout opposite last break direction. | level |
| fvg | Bullish: third low above first high; bearish: third high below first low. Third bar must close. No displacement filter in v1. | zone (bottom, top) |
| zone_retest | Candle range intersects stored zone. `directional_close` additionally requires direction-aligned body and close at/beyond far edge in direction of trade; `touch` requires overlap only. | low, high |
| level_retest | Retest of stored numeric level within percentage tolerance, using same confirmation as zone_retest. | low, high |
| engulfing | Opposite previous candle body and current directional body fully covering previous body. | low, high |

References are `$event_id.field` and can refer only to previously declared event outputs. E.g. `$gap.zone` for zone_retest, `$sweep.low` for a reference stop. Retest references must have the correct type. Captured event payload includes bar index and open timestamp for auditing. Break events are evaluated before newly confirmed pivots are published. The direction for raw pivot events is not meaningful and both labels are emitted.

## Execution and risk

`execution` is `next_candle_open`. Use `long` or `short` for a single direction, `both` with independent entry groups, or `dynamic` for the scheduled candle-direction mode. See the V0.8 guide below. `risk.account_risk_percent` (0–10%, exclusive zero) defines planned risk; `max_notional_multiple` is <=1. Stop types: `percent`, `atr` (value is multiplier of first declared ATR indicator), or `reference_level` (optional buffer percent). Target types: `percent`, `risk_reward` (value is R ratio, before costs). Wrong-side stops and invalid targets reject entries. Entry and exit slippage are adverse in the assumed trade direction; stop risk sizing accounts for both fees and estimated slippage, but gaps remain unbounded. Fee and slippage values are bps per fill. Final closure and intrabar policy are in README.

## Deliberate limitations

No dynamic executable code, limit-order fill simulation, perpetual funding, leverage/liquidation, market impact, or arbitrary discretionary concepts in this version. No inferred missing strategy-critical parameters should be automatically accepted from the AI. Review drafts. JSON validation cannot prove absence of all trading-model errors: causal algorithm tests and realistic execution assumptions are necessary.


## V0.8 composable conditions

The compatible DSL version remains `1.0`. Additive fields: `entries.long`, `entries.short` (for `direction: both` only). Each is a full ConditionGroup. Both true on one close skips that signal; an open position prevents new entries. Shared bias and risk apply to both. Directional event sequences, separate per-side risk and moving stops are not supported yet. Single-direction event/indicator combinations and pure scheduled strategies retain their prior behavior.

Operands `close[1]`, `bb.lower[1]`, etc. refer to prior *execution* bars. Positive offsets only, max 500; `[0]` is the current confirmed bar. Cross operators also compare one execution bar before the evaluation point. Higher timeframe values are close-aligned; offsets on them still count execution bars, not native HTF bars. No arbitrary arithmetic or future references. Nested `all`, `any`, `not` supported.

| Type | Parameters | Outputs |
|---|---|---|
| BOLLINGER_BANDS | period, stddev | id (SMA), id.upper, id.lower; population SD |
| DONCHIAN | period | id (midpoint), id.upper, id.lower; inclusive current window, lag by 1 for prior channel breakout |
| SUPERTREND | period (Wilder ATR), multiplier | id (line), id.direction (+1/-1); initializes bearish at first valid ATR, strict flip above upper band or below lower band |
| STOCH_RSI | period (Wilder RSI), stochastic_period, smooth_k, smooth_d | id and id.k (smoothed K), id.d; 0–100; undefined flat range yields NaN |
| VWAP | no period/anchor semantics | id; UTC daily HLC3 × base volume / cumulative base volume; incomplete first day unknown, zero cumulative volume unknown; bar-based approximation, not tick-level VWAP |

`examples/bollinger_demo.json` is a complete two-sided example. Other V0.8 examples demonstrate the new indicator and condition primitives. Fees, slippage and no-leverage cap remain in execution. No claim of market edge is made. Research Lab applies a shared candidate filter separately to each original directional entry.
