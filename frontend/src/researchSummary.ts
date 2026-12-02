import type { Research, Experiment, Metric } from "./api";
export function resultValue(
  m: Metric | undefined,
  key: keyof Metric,
): number | null {
  const v = m?.[key];
  return m && m.total_trades > 0 && typeof v === "number" && Number.isFinite(v)
    ? v
    : null;
}
export function comparison(r: Research) {
  const original = r.final_holdout.original,
    selected = r.final_holdout.selected_only;
  return (
    [
      ["win_rate_pct", "Win rate", "%"],
      ["net_return_pct", "Net return", "%"],
      ["max_drawdown_pct", "Max drawdown", "%"],
      ["net_profit", "Net profit", "$"],
      ["total_trades", "Trades", ""],
    ] as const
  ).map(([key, label, unit]) => {
    const a =
        key === "total_trades"
          ? (original?.total_trades ?? null)
          : resultValue(original, key),
      b =
        key === "total_trades"
          ? selected.total_trades
          : resultValue(selected, key);
    const delta = a === null || b === null ? null : b - a;
    return {
      key,
      label,
      unit,
      original: a,
      selected: b,
      delta,
      favorable:
        delta === null || key === "total_trades" || delta === 0
          ? null
          : key === "max_drawdown_pct"
            ? delta < 0
            : delta > 0,
    };
  });
}
export function changeSteps(r: Research): Experiment[] {
  const selected = r.experiments.find((e) => e.id === r.selection.selected_id);
  if (!selected?.hypothesis) return [];
  const result: Experiment[] = [];
  const seen = new Set<string>();
  let current: Experiment | undefined = selected;
  while (current?.hypothesis && !seen.has(current.id)) {
    seen.add(current.id);
    result.unshift(current);
    const parent: string | undefined = current.hypothesis.parent_id;
    current = parent ? r.experiments.find((e) => e.id === parent) : undefined;
  }
  return result;
}
export function decision(r: Research) {
  const code = r.analyst?.verdict ?? r.selection.verdict,
    h = r.final_holdout.selected_only,
    o = r.final_holdout.original;
  if (code === "INSUFFICIENT_DATA" || !h.total_trades || !o?.total_trades)
    return {
      title: "Not enough evidence",
      detail:
        "Too few completed trades or missing comparison data. Test more data before trusting a change.",
      tone: "warn",
    };
  if (code === "NO_VALIDATED_EDGE" || h.net_return_pct <= 0)
    return {
      title: "No reliable profitable result",
      detail:
        "A smaller loss is not a profitable strategy. Treat any changes below as experiments, not trading recommendations.",
      tone: "bad",
    };
  if (!r.selection.accepted_variant)
    return {
      title: "Keep the original for further testing",
      detail:
        "None of the changes met the earlier selection rules. No improvement is claimed.",
      tone: "neutral",
    };
  if (
    code === "IMPROVEMENT_NOT_CONFIRMED" ||
    h.net_return_pct <= o.net_return_pct ||
    h.max_drawdown_pct > o.max_drawdown_pct
  )
    return {
      title: "Improvement did not hold up",
      detail:
        "The selected change did not improve final-test return without increasing drawdown. Do not adopt based on this run.",
      tone: "warn",
    };
  if (code === "FRAGILE_POSITIVE_RESULT")
    return {
      title: "Better result, but needs more testing",
      detail:
        "The selected rules improved the final comparison, but one or more reliability checks failed.",
      tone: "warn",
    };
  if (code === "POSITIVE_IN_TESTS_NOT_PROVEN")
    return {
      title: "Promising change in this test",
      detail:
        "The selected rules improved final return without increasing drawdown. Verify on genuinely unused data before relying on them.",
      tone: "good",
    };
  return {
    title: "Review the evidence",
    detail: "Historical results do not guarantee future performance.",
    tone: "neutral",
  };
}
