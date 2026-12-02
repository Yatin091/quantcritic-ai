import type { Strategy } from "./api";
/** Explicit theoretical research override; never silently assumes executable margin. */
export function applySizing(strategy: Strategy, rpt: string): Strategy {
  const value = Number(rpt);
  if (!Number.isFinite(value) || value <= 0 || value > 100)
    throw new Error("Risk per trade must be greater than 0 and at most 100%.");
  const risk = (strategy.risk ?? {}) as Record<string, unknown>;
  return {
    ...strategy,
    risk: {
      ...risk,
      sizing_policy: "rpt_initial",
      account_risk_percent: value,
      account_risk_usdt: null,
      fixed_quantity: null,
      max_notional_multiple: null,
    },
  };
}
