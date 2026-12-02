/** Explicit simulation cost settings are separate from strategy DSL. */
export type PromptCosts = { feeBps?: number; slippageBps?: number };

function readCost(
  text: string,
  label: string,
  names: string,
): number | undefined {
  const number = "(-?(?:\\d+(?:\\.\\d+)?|\\.\\d+))";
  const unit = "(%|bps?\\b|basis points?\\b|percent\\b)";
  const words = `(?:${names})`;
  const valueAfter = new RegExp(
    `\\b${words}\\s*(?:of\\s+|is\\s+|at\\s+|[:=]\\s*)?${number}\\s*${unit}`,
    "gi",
  );
  const valueBefore = new RegExp(`${number}\\s*${unit}\\s+${words}\\b`, "gi");
  const values: number[] = [];
  for (const expression of [valueAfter, valueBefore]) {
    for (const match of text.matchAll(expression)) {
      values.push(
        Number(match[1]) * (/^(%|percent)$/i.test(match[2]) ? 100 : 1),
      );
    }
  }
  if (new RegExp(`\\b(?:no|zero)\\s+${words}\\b`, "i").test(text))
    values.push(0);
  if (!values.length) return undefined;
  if (
    values.some((value) => !Number.isFinite(value) || value < 0 || value > 100)
  ) {
    throw new Error(`${label} must be between 0 and 1% per fill (0–100 bps).`);
  }
  if (values.some((value) => Math.abs(value - values[0]) > 1e-8)) {
    throw new Error(
      `Conflicting ${label.toLowerCase()} values in the prompt. Specify one per-fill value.`,
    );
  }
  return Math.round(values[0] * 1e8) / 1e8;
}

/** Conservative support for explicit English percent / bps settings only. */
export function readPromptCosts(text: string): PromptCosts {
  const feeBps = readCost(
    text,
    "Fee",
    "(?:trading\\s+|exchange\\s+|transaction\\s+)?fees?|commissions?",
  );
  const slippageBps = readCost(
    text,
    "Slippage",
    "(?:price\\s+)?slippage|price\\s+allowance",
  );
  if (
    (feeBps !== undefined || slippageBps !== undefined) &&
    /\b(?:round[ -]?trip|total\s+for\s+entry\s+and\s+exit)\b/i.test(text)
  ) {
    throw new Error(
      "Costs must be stated per execution/fill, not round trip. Please clarify the prompt.",
    );
  }
  return { feeBps, slippageBps };
}

export function assertPromptCosts(
  costs: PromptCosts | null,
  feeBps: number,
  slippageBps: number,
): void {
  if (!costs) return;
  if (
    (costs.feeBps !== undefined && Math.abs(costs.feeBps - feeBps) > 1e-8) ||
    (costs.slippageBps !== undefined &&
      Math.abs(costs.slippageBps - slippageBps) > 1e-8)
  ) {
    throw new Error(
      "Trading costs differ from your approved prompt. Restore the prompt costs or edit and re-approve the prompt.",
    );
  }
}

export function describeCosts(settings: unknown): string {
  if (!settings || typeof settings !== "object")
    return "Applied costs unavailable in this export.";
  const { fee_bps: fee, slippage_bps: slip } = settings as Record<
    string,
    unknown
  >;
  if (
    typeof fee !== "number" ||
    typeof slip !== "number" ||
    !Number.isFinite(fee) ||
    !Number.isFinite(slip)
  ) {
    return "Applied costs unavailable in this export.";
  }
  const pct = (n: number) => Number((n / 100).toFixed(8));
  return (
    `Applied per fill: fee ${pct(fee)}% (${fee} bps); slippage ${pct(slip)}% (${slip} bps).` +
    (fee === 0 && slip === 0
      ? " Zero-cost simulation; not cost-adjusted performance."
      : "")
  );
}
