import type { Strategy } from "./api";
const words = (v: unknown) => String(v ?? "Not specified").replaceAll("_", " ");
const ops: Record<string, string> = {
  greater_than: "is above",
  less_than: "is below",
  greater_or_equal: "is at or above",
  less_or_equal: "is at or below",
  crosses_above: "crosses above",
  crosses_below: "crosses below",
  equal_to: "equals",
  not_equal_to: "does not equal",
};
export function StrategyRules({ strategy: s }: { strategy: Strategy }) {
  const rules = s as Record<string, any>,
    risk = rules.risk ?? {},
    ind = Array.isArray(rules.indicators) ? rules.indicators : [];
  const operand = (v: unknown): string => {
    if (typeof v !== "string") return String(v);
    const match = ind.find(
      (i: any) =>
        v === i.id || v.startsWith(i.id + ".") || v.startsWith(i.id + "["),
    );
    return match
      ? `${match.type}${match.type === "MACD" ? ` (${match.fast ?? 12}, ${match.slow ?? 26}, ${match.signal ?? 9})` : match.period ? ` (${match.period})` : ""}${match.timeframe ? ` on ${match.timeframe}` : ""}${v.slice(match.id.length).replace(/\[(\d+)\]/g, " [$1 bars ago]")}`
      : v.replace(/\[(\d+)\]/g, " [$1 bars ago]");
  };
  const conditions = (group: any) =>
    group?.conditions?.length ? (
      <>
        <small>
          {group.mode === "any"
            ? "Any of these conditions"
            : group.mode === "not"
              ? "Negated condition (see exact rules)"
              : "All of these conditions"}
        </small>
        <ul>
          {group.conditions.map((c: any, i: number) => (
            <li key={i}>
              {operand(c.left)} {ops[c.operator] ?? words(c.operator)}{" "}
              {operand(c.right)}
            </li>
          ))}
        </ul>
      </>
    ) : null;
  const distance = (x: any) =>
    !x
      ? "Not specified"
      : x.type === "none"
        ? "No fixed target; manage with specified exit rules"
        : x.type === "percent"
          ? `${x.value}% from entry`
          : x.type === "risk_reward"
            ? `${x.value} times the initial risk (${x.value}R)`
            : x.type === "signal_candle"
              ? `Signal candle low for buy / high for sell, buffer ${x.buffer_price_distance ? `${x.buffer_price_distance} USDT` : `${x.buffer_percent ?? 0}%`}`
              : x.type === "price_distance"
                ? `${x.value} USDT price distance`
                : x.type === "fixed_pips"
                  ? `${x.value} pips × ${risk.pip_size} USDT`
                  : x.type === "reference_level"
                    ? `${x.reference}${x.short_reference ? ` (sell: ${x.short_reference})` : ""}, buffer ${x.buffer_price_distance ? `${x.buffer_price_distance} USDT` : `${x.buffer_percent ?? 0}%`}`
                    : `${x.value ?? ""} ${words(x.type)}`;
  const schedule = rules.schedule,
    management = risk.exit_management;
  return (
    <div className="rule-review">
      <h3>{s.name}</h3>
      <div className="rule-tags">
        <span>{s.market.symbol}</span>
        <span>{s.market.timeframe} chart</span>
        <span>
          {s.direction === "both"
            ? "Buy & sell"
            : s.direction === "short"
              ? "Sell only"
              : s.direction === "dynamic"
                ? "Direction follows the signal"
                : "Buy only"}
        </span>
      </div>
      {rules.bias && (
        <div>
          <h4>Market conditions required</h4>
          {conditions(rules.bias)}
        </div>
      )}
      {rules.entry && (
        <div>
          <h4>When to enter</h4>
          {conditions(rules.entry)}
        </div>
      )}
      {rules.entries &&
        Object.entries(rules.entries)
          .filter(([, v]) => v)
          .map(([side, group]) => (
            <div key={side}>
              <h4>{side === "long" ? "When to buy" : "When to sell"}</h4>
              {conditions(group)}
            </div>
          ))}
      {Array.isArray(rules.sequence) && rules.sequence.length > 0 && (
        <div>
          <h4>Setup steps, in order</h4>
          <ol>
            {rules.sequence.map((x: any, i: number) => (
              <li key={i}>
                {words(x.direction)} {words(x.event)}
                {x.timeframe ? ` on ${x.timeframe}` : ""}
                {x.within_bars ? ` within ${x.within_bars} candles` : ""}
                {x.reference ? ` using ${x.reference}` : ""}
                {x.confirmation ? ` · ${words(x.confirmation)}` : ""}
                {x.confirmation === "wick_rejection"
                  ? ` ≥ ${100 * (x.wick_fraction ?? 0.5)}% of range`
                  : ""}
                {x.event === "order_block"
                  ? ` · ${x.ob_mode === "structure_leg" ? "Structure-leg origin" : x.ob_mode === "confirmed_impulse" ? "Confirmed impulse" : "Legacy origin"} · ${x.ob_zone ?? "wick"} zone`
                  : ""}
                {x.event === "liquidity_sweep" && x.sweep_mode === "fresh_pool"
                  ? " · fresh confirmed pool"
                  : ""}
                {x.min_displacement_ratio
                  ? ` · ${x.ob_mode === "structure_leg" ? "impulse" : "break"} body ≥ ${x.min_displacement_ratio}× recent average`
                  : ""}
                {x.ob_require_fvg ? " · imbalance in impulse leg" : ""}
                {x.fvg_mode === "confirmed_gap"
                  ? " · directional 3-candle gap" +
                    (x.min_gap_percent ? ` ≥ ${x.min_gap_percent}%` : "")
                  : ""}
                {x.first_touch_only ? " · first touch only" : ""}
              </li>
            ))}
          </ol>
          <p>Swing length: {rules.swing_length ?? "See complete rules"}</p>
        </div>
      )}
      {rules.setups &&
        Object.entries(rules.setups).map(([side, setup]: [string, any]) => (
          <div key={side}>
            <h4>{side === "long" ? "Buy setup" : "Sell setup"}</h4>
            <ol>
              {setup.sequence.map((x: any, i: number) => (
                <li key={i}>
                  {words(x.direction)} {words(x.event)}
                  {x.timeframe ? ` on ${x.timeframe}` : ""}
                  {x.reference ? ` using ${x.reference}` : ""}
                  {x.confirmation === "wick_rejection"
                    ? ` · wick ≥ ${100 * (x.wick_fraction ?? 0.5)}% of range`
                    : ""}
                  {x.event === "order_block"
                    ? ` · ${x.ob_mode === "structure_leg" ? "Structure-leg origin" : x.ob_mode === "confirmed_impulse" ? "Confirmed impulse" : "Legacy origin"} · ${x.ob_zone ?? "wick"} zone`
                    : ""}
                  {x.event === "liquidity_sweep" &&
                  x.sweep_mode === "fresh_pool"
                    ? " · fresh confirmed pool"
                    : ""}
                  {x.min_displacement_ratio
                    ? ` · ${x.ob_mode === "structure_leg" ? "impulse" : "break"} body ≥ ${x.min_displacement_ratio}× recent average`
                    : ""}
                  {x.ob_require_fvg ? " · imbalance in impulse leg" : ""}
                  {x.fvg_mode === "confirmed_gap"
                    ? " · directional 3-candle gap" +
                      (x.min_gap_percent ? ` ≥ ${x.min_gap_percent}%` : "")
                    : ""}
                  {x.first_touch_only ? " · first touch only" : ""}
                  {i ? ` · within ${x.within_bars} candles` : ""}
                </li>
              ))}
            </ol>
            {setup.invalidation && (
              <p>
                Cancel: {words(setup.invalidation.condition)}{" "}
                {setup.invalidation.reference} on{" "}
                {setup.invalidation.timeframe ??
                  rules.market?.timeframe ??
                  "execution"}{" "}
                candle close
              </p>
            )}
          </div>
        ))}
      {rules.allowed_weekdays && (
        <p>
          <b>Entry days (UTC):</b>{" "}
          {rules.allowed_weekdays
            .map((x: string) => x.slice(0, 3).toUpperCase())
            .join(" · ")}
        </p>
      )}
      {rules.max_trades_per_day && (
        <p>
          <b>Daily entry limit:</b> {rules.max_trades_per_day}
        </p>
      )}
      {rules.trading_window && (
        <p>
          <b>Entry session:</b> {rules.trading_window.start}–
          {rules.trading_window.end} ({rules.trading_window.timezone}; end
          exclusive)
        </p>
      )}
      {schedule && (
        <div>
          <h4>Time-based entry</h4>
          <dl>
            {Object.entries(schedule)
              .filter(([, v]) => v !== null)
              .map(([k, v]) => (
                <div key={k}>
                  <dt>{words(k)}</dt>
                  <dd>
                    {Array.isArray(v)
                      ? v
                          .map((x) =>
                            String(x).replace(/^./, (c) => c.toUpperCase()),
                          )
                          .join(", ")
                      : typeof v === "object"
                        ? JSON.stringify(v)
                        : words(v)}
                  </dd>
                </div>
              ))}
          </dl>
          <p>
            {rules.allowed_weekdays || schedule.allowed_weekdays
              ? "Only listed UTC entry weekdays. Open trades remain managed on other days."
              : "Entries allowed every UTC day."}
          </p>
        </div>
      )}
      <div>
        <h4>Entry and exit rules</h4>
        <dl>
          <div>
            <dt>Entry timing</dt>
            <dd>
              {rules.execution === "next_candle_open"
                ? "Next candle open"
                : words(rules.execution)}
            </dd>
          </div>
          <div>
            <dt>Stop loss</dt>
            <dd>{distance(risk.stop_loss)}</dd>
          </div>
          <div>
            <dt>Profit target</dt>
            <dd>{distance(risk.take_profit)}</dd>
          </div>
          <div>
            <dt>Position sizing</dt>
            <dd>Configured in Test Strategy (RPT)</dd>
          </div>
          {risk.point_size_source && (
            <div>
              <dt>Point size source</dt>
              <dd>
                {words(risk.point_size_source)} {risk.point_size ?? ""}
              </dd>
            </div>
          )}
        </dl>
      </div>
      {rules.position_exit && (
        <div>
          <h4>When to close the remaining position</h4>
          {rules.position_exit.max_holding_bars && (
            <p>
              Exit at the next open after {rules.position_exit.max_holding_bars}{" "}
              completed {s.market.timeframe} candles from entry.
            </p>
          )}
          {rules.position_exit.long && (
            <div>
              <b>Buy position exit</b>
              {conditions(rules.position_exit.long)}
            </div>
          )}
          {rules.position_exit.short && (
            <div>
              <b>Sell position exit</b>
              {conditions(rules.position_exit.short)}
            </div>
          )}
          <p>
            Protective stop and target remain active; rule exits fill at the
            next open.
          </p>
        </div>
      )}
      {management && (
        <div>
          <h4>Manage open trades</h4>
          {management.breakeven && (
            <p>
              Move stop to entry after {management.breakeven.trigger_r}R{" "}
              {management.breakeven.trigger_mode === "touch"
                ? "price touch"
                : "candle close"}
              ; active from next candle (before costs).
            </p>
          )}
          {management.stop_locks?.map((p: any, i: number) => (
            <p key={"lock" + i}>
              <b>Profit lock:</b> at {p.trigger_r}R ({p.trigger_mode}), move
              stop to +{p.lock_r}R from entry, effective next candle.
            </p>
          ))}
          {management.trailing_stop && (
            <p>
              <b>Continuous trailing:</b> distance{" "}
              {management.trailing_stop.value}{" "}
              {management.trailing_stop.type === "risk_multiple"
                ? "R"
                : words(management.trailing_stop.type)}
              , activated at {management.trailing_stop.activation_r}R (
              {management.trailing_stop.activation_mode ?? "close"}); reference{" "}
              {words(management.trailing_stop.basis ?? "close")}
              {management.trailing_stop.atr_id
                ? ` using ${management.trailing_stop.atr_id}`
                : ""}
              . Updates next candle; never loosens.
            </p>
          )}
          {management.partial_targets?.map((p: any, i: number) => (
            <p key={i}>
              Close {p.quantity_percent}% of position at {p.at_r}R.
            </p>
          ))}
        </div>
      )}
      {rules.invalidation && (
        <p>
          <b>Cancel setup:</b> {words(rules.invalidation.condition)}{" "}
          {rules.invalidation.reference} on{" "}
          {rules.invalidation.timeframe ??
            rules.market?.timeframe ??
            "execution"}{" "}
          candle close
        </p>
      )}
      <details>
        <summary>Indicator settings and exact rules</summary>
        <pre className="jsonview">{JSON.stringify(s, null, 2)}</pre>
      </details>
      <p className="muted tiny">
        This is a readable summary of the generated rules, not an independent
        accuracy check. Inspect the complete rules for exceptions and defaults
        before approval.
      </p>
    </div>
  );
}
