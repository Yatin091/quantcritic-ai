import type { Annotation } from "./tradeAnnotations";
export type Strategy = {
  name: string;
  market: { symbol: string; timeframe: string };
  direction?: string;
  [key: string]: unknown;
};
export type SizingSummary = {
  research_rpt_trades?: number;
  fixed_initial_rpt_trades?: number;
  trades_with_evidence: number;
  capital_limited_trades: number;
  exchange_limited_trades: number;
  mean_requested_risk_pct: number;
  mean_effective_risk_pct: number;
  mean_risk_budget_utilization_pct: number;
};
export type PositionSizing = {
  sizing_mode?: string;
  risk_base?: number;
  risk_basis?: string;
  current_equity_risk_pct?: number;
  requested_quantity?: number;
  equity: number;
  requested_risk: number;
  requested_risk_pct: number;
  unit_stop_risk: number;
  risk_based_quantity: number;
  capital_limited_quantity: number | null;
  executed_quantity: number;
  planned_risk: number;
  effective_risk_pct: number;
  risk_budget_utilization_pct: number;
  required_exposure_multiple: number;
  permitted_exposure_multiple: number | null;
  actual_exposure_multiple: number;
  entry_notional: number;
  entry_fee: number;
  limits: string[];
};
export type Metric = {
  position_sizing?: SizingSummary | null;
  total_trades: number;
  net_return_pct: number;
  net_profit: number;
  win_rate_pct: number | null;
  max_drawdown_pct: number;
  profit_factor: number | null;
  expectancy: number | null;
  sharpe_annualized: number | null;
  total_fees: number;
  max_losing_streak: number;
  average_r: number | null;
  [key: string]: unknown;
};
export type StopChange = {
  effective_timestamp: number;
  stop: number;
  reason: string;
  previous_stop?: number;
  confirmation_close?: number;
  trigger_r?: number;
  lock_r?: number;
  trigger_price?: number;
  trigger_mode?: string;
  basis_price?: number;
  distance?: number;
  trail_basis?: string;
};
export type ExitFill = {
  timestamp: number;
  reason: string;
  price: number;
  quantity: number;
  net_pnl: number;
  fees: number;
  trigger_price: number;
};
export type Trade = {
  position_sizing?: PositionSizing;
  stop_history?: StopChange[];
  exit_fills?: ExitFill[];
  active_stop?: number;
  weighted_exit_price?: number;
  requested_risk_percent?: number;
  planned_risk_percent?: number;
  exposure_multiple?: number;
  risk_budget?: number;
  entry_timestamp: number;
  exit_timestamp: number;
  entry: number;
  exit: number;
  stop: number;
  target: number | null;
  direction: string;
  net_pnl: number;
  r_multiple: number;
  fees: number;
  exit_reason: string;
  quantity?: number;
  gross_pnl?: number;
  planned_risk?: number;
  signal_timestamp?: number;
  events?: unknown;
  entry_evidence?: unknown;
};
export type Dataset = {
  candles: number;
  start_ms: number;
  end_ms_exclusive: number;
  sha256: string;
  timeframe: string;
};
export type Diagnostic = { code: string; detail: string };
export type Candle = {
  timestamp: number;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
};
export type Backtest = {
  engine_version?: string;
  run_request?: { strategy: Strategy; data: unknown; settings: unknown } | null;
  data_source: string;
  strategy: string;
  synthetic: boolean;
  candle_count: number;
  dataset: Dataset;
  metrics: Metric;
  diagnostics: Diagnostic[];
  trades: Trade[];
  equity: { timestamp: number; equity: number; drawdown_pct: number }[];
  initial_capital: number;
  final_capital: number;
  trade_evidence?: {
    rows: number[][];
    windows: { parts: number[][]; split: boolean }[];
    note: string;
    continuous?: boolean;
    native_timeframe?: string;
    annotations?: Annotation[][];
    indicators?: {
      id: string;
      label: string;
      timeframe: string;
      values: (number | null)[];
    }[];
    annotation_note?: string;
  };
  chart: {
    native_tail?: Candle[];
    candles: Candle[];
    stride: number;
    execution_timeframe: string;
    note: string;
  };
};
export type Experiment = {
  id: string;
  strategy: Strategy;
  hypothesis: null | {
    rationale: string;
    indicator: string;
    period: number;
    threshold: number | null;
    operator: string;
    timeframe: string | null;
    label?: string;
    conditions?: Record<string, string>;
    parent_id?: string;
    family?: string;
    kind?: string;
  };
  development: Metric;
  validation: Metric;
  relative_eligible: boolean;
  rejection_reasons: string[];
  selected: boolean;
};
export type AnalystComparison = Record<
  string,
  { original: number | null; selected: number | null; delta: number | null }
>;
export type ResearchAnalyst = {
  key_observations?: string[];
  verdict: string;
  summary: string;
  selection_locked_before_holdout: boolean;
  selected_is_variant: boolean;
  comparisons: Record<string, AnalystComparison>;
  findings: {
    code: string;
    severity: string;
    title: string;
    detail: string;
    action: string;
  }[];
  walk_forward_relative_wins: number;
  walk_forward_folds: number;
  decision_note: string;
  limitations: string[];
};
export type ResearchExperience = {
  status: string;
  note?: string;
  recent: {
    created: string;
    dataset_sha256: string;
    source: string;
    symbol: string;
    timeframe: string;
    verdict: string;
    selected_id: string;
    validation_return_pct: number;
    holdout_return_pct: number;
  }[];
};
export type ResearchTrade = Trade & {
  chart?: {
    bars: number[][];
    display_ms: number;
    native_ms: number;
    partial_edges: boolean;
  };
};
export type Research = {
  hypothesis_screening?: {
    requested: number;
    evaluated: number;
    rejected: { hypothesis: string; reason: string }[];
    scope: string;
  };
  performance?: {
    feature_cache_hits: number;
    feature_cache_misses: number;
    elapsed_seconds: number;
  };
  presentation_version?: string;
  analyst?: ResearchAnalyst;
  experience?: ResearchExperience;
  proposal_source?: string;
  proposal_warning?: string | null;
  version: string;
  mode: string;
  data_source: string;
  dataset: Dataset;
  splits: Record<string, number>;
  experiments: Experiment[];
  ranking: string[];
  selection: {
    selected_id: string;
    selected: string;
    accepted_variant: boolean;
    verdict: string;
    rule: string;
  };
  walk_forward: {
    folds: {
      fold: number;
      selected_id: string;
      test_start_timestamp: number;
      test_metrics: Metric;
      original_test: Metric;
    }[];
    warning: string;
  };
  cost_stress: {
    scenarios: {
      scenario: string;
      status: string;
      fee_bps: number;
      slippage_bps: number;
      metrics?: Metric;
    }[];
  };
  monte_carlo: { status: string; [key: string]: unknown };
  sensitivity: {
    strategy_id: string;
    baseline: Metric;
    neighbors: {
      hypothesis: {
        indicator: string;
        period: number;
        threshold: number | null;
      };
      metrics: Metric;
    }[];
  };
  robustness: {
    score_pct: number;
    checks: Record<string, boolean>;
    warning: string;
  };
  final_holdout: {
    curves?: { original: number[][]; selected: number[][] };
    trade_examples?: Record<string, ResearchTrade[]>;
    selected_only: Metric;
    original?: Metric;
    start_timestamp: number;
  };
  report: { summary: string; backtest_evaluations: number; html?: string };
  diagnostics: Diagnostic[];
  warning: string;
};
export type InterpretationAudit = {
  status: string;
  checks: {
    field: string;
    requested: string;
    generated: string;
    status: string;
  }[];
  matched: number;
  mismatched: number;
  scope: string;
};
export type ParseResult = {
  status: string;
  questions: string[];
  assumptions: string[];
  strategy: Strategy | null;
  requires_user_approval: boolean;
  interpretation_report?: InterpretationAudit | null;
  intelligence?: { source: string; memory_id?: number; mode?: string };
};
export const interval: Record<string, number> = {
  "1m": 60000,
  "5m": 300000,
  "15m": 900000,
  "30m": 1800000,
  "1h": 3600000,
  "4h": 14400000,
  "1d": 86400000,
};
export async function api<T>(url: string, body?: unknown): Promise<T> {
  const response = await fetch(
    url,
    body === undefined
      ? {}
      : {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body),
        },
  );
  const raw = await response.text();
  let data: any;
  try {
    data = JSON.parse(raw);
  } catch {
    throw new Error(
      `Backend returned non-JSON (${response.status}). Is FastAPI running on port 8000?`,
    );
  }
  if (!response.ok) {
    const detail = data?.detail;
    throw new Error(
      typeof detail === "string"
        ? detail
        : Array.isArray(detail)
          ? detail
              .map((x: any) => `${x.loc?.join(".") ?? ""}: ${x.msg}`)
              .join("\n")
          : `HTTP ${response.status}`,
    );
  }
  return data as T;
}
export const fmt = (v: unknown, d = 2) =>
  typeof v === "number" && Number.isFinite(v)
    ? v.toLocaleString("en-US", {
        minimumFractionDigits: d,
        maximumFractionDigits: d,
      })
    : "—";
export const pct = (v: unknown) =>
  typeof v === "number" && Number.isFinite(v)
    ? `${v > 0 ? "+" : ""}${fmt(v)}%`
    : "—";
export const money = (v: unknown) =>
  typeof v === "number" && Number.isFinite(v)
    ? `${v < 0 ? "-" : ""}$${fmt(Math.abs(v))}`
    : "—";
export const date = (v: number) =>
  new Date(v).toISOString().slice(0, 16).replace("T", " ") + " UTC";
export function download(name: string, value: unknown) {
  const u = URL.createObjectURL(
    new Blob([JSON.stringify(value, null, 2)], { type: "application/json" }),
  );
  const a = document.createElement("a");
  a.href = u;
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(u), 1000);
}

export async function streamResearch(
  body: unknown,
  onProgress: (message: string) => void,
): Promise<Research> {
  const res = await fetch("/api/research/analyst/stream", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!res.ok || !res.body) {
    const raw = await res.text();
    let detail: unknown;
    try {
      detail = JSON.parse(raw).detail;
    } catch {}
    throw new Error(
      typeof detail === "string"
        ? detail
        : `Research request failed (${res.status})`,
    );
  }
  const reader = res.body.getReader(),
    decoder = new TextDecoder();
  let buffer = "",
    result: Research | undefined;
  function consume(line: string) {
    if (!line.trim()) return;
    const event = JSON.parse(line);
    if (event.type === "progress") onProgress(event.message);
    else if (event.type === "result") result = event.result;
    else if (event.type === "error") throw new Error(event.message);
  }
  try {
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      let i: number;
      while ((i = buffer.indexOf("\n")) !== -1) {
        consume(buffer.slice(0, i));
        buffer = buffer.slice(i + 1);
      }
    }
    buffer += decoder.decode();
    consume(buffer);
    if (!result)
      throw new Error("Research stream ended without a completed result.");
    return result;
  } finally {
    await reader.cancel().catch(() => {});
    reader.releaseLock();
  }
}
export function hypothesisLabel(h: Experiment["hypothesis"]): string {
  if (!h) return "Original";
  if (h.label) return h.label;
  const op =
    h.operator === "greater_than"
      ? ">"
      : h.operator === "less_than"
        ? "<"
        : h.operator.replaceAll("_", " ");
  return h.threshold === null
    ? `Price ${op} ${h.indicator}(${h.period})`
    : `${h.indicator}(${h.period}) ${op} ${h.threshold}`;
}
