import type { Metric, Research } from "./api";
export type Level = "Low" | "Medium" | "High";
export type Signal = {
  label: string;
  value: string;
  detail: string;
  tone: "good" | "warn" | "bad" | "neutral";
};
export const DEPTH = {
  Low: { experiments: 2, folds: 2, simulations: 100, min_trades: 20, seed: 42 },
  Medium: {
    experiments: 3,
    folds: 3,
    simulations: 1000,
    min_trades: 20,
    seed: 42,
  },
  High: {
    experiments: 6,
    folds: 5,
    simulations: 5000,
    min_trades: 20,
    seed: 42,
  },
} as const;
export const finite = (v: unknown): v is number =>
  typeof v === "number" && Number.isFinite(v);
const num = (v: number) =>
  v.toLocaleString("en-US", { maximumFractionDigits: 2 });
export const percent = (v: unknown) =>
  finite(v) ? `${v > 0 ? "+" : ""}${num(v)}%` : "Not available";
export const dollars = (v: unknown) =>
  finite(v) ? `${v < 0 ? "−" : ""}$${num(Math.abs(v))}` : "Not available";
export function drawdown(m: Metric): Signal {
  const d = m.max_drawdown_pct;
  if (!finite(d) || !m.total_trades)
    return {
      label: "Historical account risk",
      value: "Not enough data",
      detail: "No usable completed-trade sample.",
      tone: "neutral",
    };
  const value = d <= 10 ? "Low" : d <= 20 ? "Medium" : "High";
  return {
    label: "Historical account risk",
    value,
    detail: `Worst observed drop from an account peak: ${num(d)}%. Risk levels are illustrative (up to 10%, up to 20%, above 20%), not maximum possible future loss.`,
    tone: value === "Low" ? "good" : value === "Medium" ? "warn" : "bad",
  };
}
export function outcome(m: Metric): Signal {
  if (!m.total_trades || !finite(m.net_return_pct))
    return {
      label: "Did it make money?",
      value: "Not enough evidence",
      detail: "No completed trades or usable return.",
      tone: "neutral",
    };
  return {
    label: "Did it make money?",
    value:
      m.net_return_pct > 0
        ? "Profitable in this test"
        : m.net_return_pct < 0
          ? "Loss in this test"
          : "Break-even in this test",
    detail: `${dollars(m.net_profit)} net result (${percent(m.net_return_pct)}) after modeled trading costs. ${m.total_trades < 30 ? "Small sample; results may be unstable." : "Historical performance, not a future prediction."}`,
    tone: m.net_return_pct > 0 ? "good" : m.net_return_pct < 0 ? "bad" : "warn",
  };
}
export type Regime = {
  name: string;
  trades: number;
  net_pnl: number;
  win_rate_pct?: number | null;
};
export function regimes(m: Metric): Regime[] {
  const r = m.regime_breakdown;
  if (!r || typeof r !== "object") return [];
  return Object.entries(r)
    .filter(([, x]) => x && finite(x.trades) && finite(x.net_pnl))
    .map(([name, x]) => ({ name, ...x }))
    .filter((x) => x.trades > 0) as Regime[];
}
export function marketName(s: string) {
  return s === "trending"
    ? "Trending market"
    : s === "ranging"
      ? "Sideways market"
      : s === "unknown"
        ? "Unclassified market"
        : s.replaceAll("_", " ");
}
export function observations(m: Metric): Signal[] {
  const out: Signal[] = [];
  if (m.total_trades < 30)
    out.push({
      label: "Trade sample",
      value: "Limited",
      detail: `Only ${m.total_trades} completed trades. A larger sample is needed before drawing strong conclusions.`,
      tone: "warn",
    });
  if (m.total_trades && finite(m.expectancy) && m.expectancy < 0)
    out.push({
      label: "Average trade",
      value: "Losing money",
      detail: `Average net result per closed trade: ${dollars(m.expectancy)}.`,
      tone: "bad",
    });
  if (finite(m.total_fees) && m.total_fees > 0) {
    const pre = m.net_profit + m.total_fees;
    out.push({
      label: "Trading charges",
      value: dollars(m.total_fees),
      detail:
        m.net_profit < 0
          ? pre > 0
            ? "Adding recorded fees back would turn the result positive. This is accounting, not a new backtest."
            : "Even adding recorded fees back leaves no positive result; fees alone do not explain the loss."
          : "Fees reduce profits; research can test higher trading costs.",
      tone: m.net_profit < 0 ? "warn" : "neutral",
    });
  }
  if (m.max_losing_streak >= 5)
    out.push({
      label: "Consecutive losses",
      value: `${m.max_losing_streak} in a row`,
      detail: "This losing streak occurred in the historical test.",
      tone: "warn",
    });
  for (const r of regimes(m))
    if (r.name !== "unknown" && r.trades >= 10 && r.net_pnl < 0)
      out.push({
        label: marketName(r.name),
        value: "Losses observed",
        detail: `${dollars(r.net_pnl)} across ${r.trades} trades. Test whether avoiding these conditions helps; this does not prove the cause.`,
        tone: "bad",
      });
  if (finite(m.ambiguous_bars) && m.ambiguous_bars > 0)
    out.push({
      label: "Uncertain candle execution",
      value: `${m.ambiguous_bars} bars`,
      detail:
        "Some candles touched both exits; the engine used conservative ordering. Actual sequence may differ.",
      tone: "warn",
    });
  return out;
}
export const verdictText: Record<string, string> = {
  INSUFFICIENT_DATA: "Not enough evidence",
  NO_VALIDATED_EDGE: "Reliable profitability not established",
  IMPROVEMENT_NOT_CONFIRMED: "Improvement did not hold up",
  FRAGILE_POSITIVE_RESULT: "Positive but fragile",
  POSITIVE_IN_TESTS_NOT_PROVEN: "Encouraging, not proven",
};
export function researchDecision(r: Research): Signal {
  const code = r.analyst?.verdict ?? r.selection.verdict;
  const h = r.final_holdout.selected_only;
  return {
    label: "Research conclusion",
    value: verdictText[code] ?? "Review required",
    detail:
      code === "INSUFFICIENT_DATA"
        ? `Too few completed trades: ${r.experiments.find((e) => e.selected)?.validation.total_trades ?? 0} in selection and ${h.total_trades} in the final test. A longer available historical window may help; do not lower the minimum just to accept a change.`
        : code === "NO_VALIDATED_EDGE"
          ? "The selected rules did not make money in both the selection and final test periods."
          : code === "IMPROVEMENT_NOT_CONFIRMED"
            ? "The chosen change did not beat the original on the final return and risk criteria."
            : code === "FRAGILE_POSITIVE_RESULT"
              ? "Historical returns were positive, but one or more stability checks failed."
              : code === "POSITIVE_IN_TESTS_NOT_PROVEN"
                ? "Historical evidence is encouraging, not proof of future profits."
                : "Inspect the detailed evidence before interpreting this result.",
    tone:
      code === "NO_VALIDATED_EDGE"
        ? "bad"
        : code === "POSITIVE_IN_TESTS_NOT_PROVEN" && h.total_trades
          ? "good"
          : code === "INSUFFICIENT_DATA"
            ? "neutral"
            : "warn",
  };
}
export function riskSignals(r: Research): Signal[] {
  const h = r.final_holdout.selected_only;
  const checks = Object.values(r.robustness.checks);
  const n = checks.filter(Boolean).length;
  const folds = r.walk_forward.folds.filter(
    (f) =>
      f.test_metrics.total_trades > 0 && finite(f.test_metrics.net_return_pct),
  );
  const wins = folds.filter((f) => f.test_metrics.net_return_pct > 0).length;
  const cost = r.cost_stress.scenarios.filter(
    (s) => s.status === "OK" && s.metrics && finite(s.metrics.net_return_pct),
  );
  const costComplete =
    cost.length > 0 && cost.length === r.cost_stress.scenarios.length;
  const positive = cost.filter((s) => s.metrics!.net_return_pct > 0).length;
  const mc = r.monte_carlo;
  const neg = mc.negative_return_frequency_pct;
  const sim = mc.status === "OK" && finite(neg);
  const neighbors = r.sensitivity.neighbors.filter(
    (s) => s.metrics.total_trades > 0 && finite(s.metrics.net_return_pct),
  );
  return [
    drawdown(h),
    {
      label: "Stability across market periods",
      value: !folds.length
        ? "Not enough data"
        : wins === folds.length
          ? "High"
          : wins * 2 >= folds.length
            ? "Medium"
            : "Low",
      detail: `${wins} of ${folds.length} evaluated periods with closed trades finished profitable. Windows overlap earlier research; this is not an independent final test.`,
      tone: !folds.length
        ? "neutral"
        : wins === folds.length
          ? "good"
          : wins * 2 >= folds.length
            ? "warn"
            : "bad",
    },
    {
      label: "Resistance to higher costs",
      value: !costComplete
        ? "Incomplete"
        : positive === cost.length
          ? "High"
          : positive
            ? "Medium"
            : "Low",
      detail: `${positive} of ${cost.length} available cost scenarios stayed profitable in the selection period.`,
      tone: !costComplete
        ? "neutral"
        : positive === cost.length
          ? "good"
          : positive
            ? "warn"
            : "bad",
    },
    {
      label: "Loss risk in alternative trade paths",
      value: !sim
        ? "Not enough data"
        : neg < 20
          ? "Low"
          : neg < 50
            ? "Medium"
            : "High",
      detail: sim
        ? `${neg < 20 ? "Relatively few" : neg < 50 ? "A substantial share of" : "At least half of"} alternative paths finished with a loss. Based on past trades, not a forecast.`
        : "The available trade sample could not support this test.",
      tone: !sim ? "neutral" : neg < 20 ? "good" : neg < 50 ? "warn" : "bad",
    },
    {
      label: "Research checklist",
      value: !checks.length
        ? "Not available"
        : n === checks.length
          ? "High"
          : n * 2 >= checks.length
            ? "Medium"
            : "Low",
      detail: `${n} of ${checks.length} pre-final-test checks passed. This is a checklist, not a probability of profit.`,
      tone: !checks.length
        ? "neutral"
        : n === checks.length
          ? "good"
          : n * 2 >= checks.length
            ? "warn"
            : "bad",
    },
    {
      label: "Small rule changes",
      value: !neighbors.length
        ? "Not tested"
        : neighbors.every((s) => s.metrics.net_return_pct > 0) &&
            r.sensitivity.baseline.net_return_pct > 0
          ? "Encouraging"
          : "Needs review",
      detail: neighbors.length
        ? `${neighbors.filter((s) => s.metrics.net_return_pct > 0).length} of ${neighbors.length} nearby variants profitable. This tests ${r.sensitivity.strategy_id === r.selection.selected_id ? "the selected rules" : "a rejected candidate, not the selected rules"}.`
        : "No eligible neighboring rule variants were tested.",
      tone: !neighbors.length
        ? "neutral"
        : neighbors.every((s) => s.metrics.net_return_pct > 0) &&
            r.sensitivity.baseline.net_return_pct > 0
          ? "good"
          : "warn",
    },
  ];
}

export function ideaDescription(
  h: NonNullable<Research["experiments"][number]["hypothesis"]>,
): { title: string; detail: string } {
  const tf = h.timeframe ? ` on the ${h.timeframe} chart` : "";
  switch (h.indicator) {
    case "SCHEDULE_RULE":
    case "EXIT_RULE":
    case "PRICE_ACTION":
      return {
        title: h.label ?? "Price action rule change",
        detail: h.rationale,
      };
    case "ADX":
      return {
        title:
          h.operator === "greater_than"
            ? "Trade when the market has a stronger trend"
            : "Trade when the trend is weaker",
        detail: `Add a trend-strength filter${tf}; test whether skipping other conditions helps.`,
      };
    case "EMA":
    case "SMA":
      return {
        title: "Use a moving-average price filter",
        detail: `Only allow entries that meet the additional price-versus-average rule${tf}.`,
      };
    case "RSI":
      return {
        title: "Filter trades by price momentum",
        detail: `Add a momentum filter${tf} before allowing an entry.`,
      };
    case "RANGE_POSITION":
      return {
        title: "Filter entries by position in the recent range",
        detail: `Only trade from the specified part of the recent price range${tf}.`,
      };
    default:
      return {
        title: "Add an entry filter",
        detail: "Inspect the exact proposed rules for the filter.",
      };
  }
}
