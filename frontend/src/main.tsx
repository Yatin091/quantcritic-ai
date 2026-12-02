// QuantCritic release: explicit execution cost contract
import {
    readPromptCosts,
    assertPromptCosts,
    describeCosts,
    type PromptCosts,
} from "./runSettings";
import { TraderResearchSummary } from "./TraderResearchSummary";
import {
    DEPTH,
    type Level,
    type Signal,
    drawdown,
    outcome,
    observations,
    regimes,
    marketName,
    riskSignals,
    researchDecision,
    ideaDescription,
} from "./traderAnalysis";
import { StrategyRules } from "./StrategyRules";
import { ResearchReview } from "./ResearchReview";
import { InterpretationReport } from "./InterpretationReport";
import React, { useEffect, useState, type ReactNode } from "react";
import { createRoot } from "react-dom/client";
import {
    Activity,
    ArrowRight,
    BrainCircuit,
    CandlestickChart,
    Check,
    ChevronDown,
    CircleAlert,
    Database,
    Download,
    FlaskConical,
    History,
    LayoutDashboard,
    RefreshCw,
    ShieldCheck,
    Sparkles,
    Terminal,
    Menu,
} from "lucide-react";
import {
    api,
    streamResearch,
    hypothesisLabel,
    fmt,
    pct,
    money,
    date,
    download,
    interval,
    type Strategy,
    type Metric,
    type Backtest,
    type Research,
    type ParseResult,
    type Trade,
    type Diagnostic,
} from "./api";
import { Bars, CandleChart, Curve } from "./charts";
import { saveBacktestReport, exitLabel } from "./BacktestReport";
import { TradeSnapshot, TradeInspector } from "./tradeView";
import { SizingOverview } from "./PositionSizing";
import { SizingControl, applySizing } from "./SizingControl";
import managed from "./managed.json";
import bollinger from "./bollinger.json";
import mtf from "./mtf.json";
import ema from "./ema.json";
import smc from "./smc.json";
import "./style.css";
const pages = [
    { name: "Overview", icon: LayoutDashboard },
    { name: "AI Strategy", icon: BrainCircuit },
    { name: "Backtesting", icon: CandlestickChart },
    { name: "Research Lab", icon: FlaskConical },
    { name: "Risk & Robustness", icon: ShieldCheck },
    { name: "Run History", icon: History },
] as const;
type Page = (typeof pages)[number]["name"];
const templates = {
    mtf: mtf.strategy,
    ema: ema.strategy,
    smc: smc.strategy,
    bollinger: bollinger.strategy,
    managed: managed.strategy,
};
const exampleText =
    "Trade BTCUSDT long only. Require bullish break-based market structure on the 4H timeframe using swing length 3. Maintain bullish bias throughout the setup. Detect a sell-side liquidity sweep on 15m. Then wait for bullish CHoCH on 5m within 15 candles, bullish FVG on 5m within 10 candles and FVG retest with bullish directional close within 20 candles. Enter at next 5m candle open. Stop loss 0.1 percent below swept low. Target 3R. Invalidate setup if a 5m candle closes below swept low.";
const human = (s: string) => s.replaceAll("_", " ");
const tone = (v: number | null) =>
    v === null ? "" : v >= 0 ? "positive-text" : "negative-text";
function Panel({
    title,
    sub,
    action,
    children,
}: {
    title: string;
    sub?: string;
    action?: ReactNode;
    children: ReactNode;
}) {
    return (
        <section className="panel">
            <header className="panel-head">
                <div>
                    <h2>{title}</h2>
                    {sub && <p>{sub}</p>}
                </div>
                {action}
            </header>
            {children}
        </section>
    );
}
function Stat({
    label,
    value,
    sub,
    kind = "",
}: {
    label: string;
    value: string;
    sub?: string;
    kind?: string;
}) {
    return (
        <div className="stat">
            <span>{label}</span>
            <strong className={kind}>{value}</strong>
            {sub && <small>{sub}</small>}
        </div>
    );
}
function Empty({
    title,
    children,
    action,
}: {
    title: string;
    children: ReactNode;
    action?: ReactNode;
}) {
    return (
        <div className="empty">
            <Activity size={30} />
            <h3>{title}</h3>
            <p>{children}</p>
            {action}
        </div>
    );
}
function Diagnostics({ rows }: { rows: Diagnostic[] }) {
    return (
        <div className="diagnostics">
            {rows.length === 0 ? (
                <p className="muted">No diagnostics reported.</p>
            ) : (
                rows.map((r, i) => (
                    <div key={i}>
                        <CircleAlert size={17} />
                        <span>
                            <b>{human(r.code)}</b>
                            <small>{r.detail}</small>
                        </span>
                    </div>
                ))
            )}
        </div>
    );
}
function Metrics({ m }: { m: Metric }) {
    return (
        <div className="stats four">
            <Stat
                label="Net return"
                value={pct(m.net_return_pct)}
                kind={tone(m.net_return_pct)}
                sub={money(m.net_profit) + " net P&L"}
            />
            <Stat
                label="Max drawdown"
                value={fmt(m.max_drawdown_pct) + "%"}
                sub="Full engine equity"
            />
            <Stat
                label="Win rate"
                value={m.win_rate_pct === null ? "—" : fmt(m.win_rate_pct) + "%"}
                sub={`${m.total_trades} closed trades`}
            />
            <Stat
                label="Profit factor"
                value={fmt(m.profit_factor)}
                sub={`Fees ${money(m.total_fees)}`}
            />
        </div>
    );
}
function DatasetInfo({
    d,
    source,
}: {
    d: {
        candles: number;
        timeframe: string;
        start_ms: number;
        end_ms_exclusive: number;
        sha256: string;
    };
    source: string;
}) {
    return (
        <div className="dataset">
            <Database size={18} />
            <div>
                <b>
                    {d.candles.toLocaleString()} candles · {d.timeframe} ·{" "}
                    {source === "demo" ? "Synthetic demo" : source.toUpperCase()}
                </b>
                <small>
                    {date(d.start_ms)} → {date(d.end_ms_exclusive)} (exclusive)
                </small>
                <small className="hash" title={d.sha256}>
                    SHA-256 {d.sha256}
                </small>
            </div>
        </div>
    );
}
function App() {
    const [page, setPage] = useState<Page>("Overview");
    const [mobile, setMobile] = useState(false);
    const [health, setHealth] = useState<{
        status: string;
        version: string;
        ai_configured: boolean;
    } | null>(null);
    const [healthState, setHealthState] = useState("Checking");
    const [text, setText] = useState("");
    const [dsl, setDsl] = useState("");
    const [approved, setApproved] = useState<Strategy | null>(null);
    const [parsed, setParsed] = useState<ParseResult | null>(null);
    const [validation, setValidation] = useState("");
    const [memoryStats, setMemoryStats] = useState<{
        active_examples: number;
        saved_versions: number;
        local_drafts: number;
        counters: Record<string, number>;
    } | null>(null);
    const [learned, setLearned] = useState("");
    const [autoLearn, setAutoLearn] = useState(true);
    const [tradeFilter, setTradeFilter] = useState("all");
    const [start, setStart] = useState("2024-11-25");
    const [end, setEnd] = useState("2026-11-25");
    const [capital, setCapital] = useState(10000);
    const [fee, setFee] = useState(0);
    const [slip, setSlip] = useState(0);
    const [rpt, setRpt] = useState("1");
    const [promptCosts, setPromptCosts] = useState<PromptCosts | null>(null);
    const [depth, setDepth] = useState<Level>("Medium");
    const [useAI, setUseAI] = useState(true);
    const [advanced, setAdvanced] = useState(false);
    const [progress, setProgress] = useState("");
    const [completed, setCompleted] = useState(0);
    const [busy, setBusy] = useState("");
    const [error, setError] = useState("");
    const [started, setStarted] = useState(0);
    const [elapsed, setElapsed] = useState(0);
    const [backtest, setBacktest] = useState<Backtest | null>(null);
    const [research, setResearch] = useState<Research | null>(null);
    const [focus, setFocus] = useState<Trade | null>(null);
    const [tradePage, setTradePage] = useState(0);
    const [history, setHistory] = useState<
        {
            id: number;
            type: string;
            name: string;
            source: string;
            result: Backtest | Research;
            when: string;
        }[]
    >([]);
    function go(p: Page) {
        setPage(p);
        setMobile(false);
        window.scrollTo({ top: 0, behavior: "auto" });
    }
    async function checkHealth() {
        setHealthState("Checking");
        try {
            const h = await api<typeof health>("/health");
            setHealth(h);
            setHealthState(h?.status === "ok" ? "Connected" : "Unavailable");
        } catch {
            setHealth(null);
            setHealthState("Offline");
        }
    }
    async function refreshMemory() {
        try {
            setMemoryStats(await api<typeof memoryStats>("/api/intelligence/stats"));
        } catch {
            setMemoryStats(null);
        }
    }
    useEffect(() => {
        void checkHealth();
        void refreshMemory();
    }, []);
    useEffect(() => {
        if (focus && page === "Backtesting")
            document
                .getElementById("trade-inspector")
                ?.scrollIntoView({ behavior: "smooth", block: "start" });
    }, [focus, page]);
    useEffect(() => {
        if (!busy) return;
        const t = window.setInterval(
            () => setElapsed(Math.floor((Date.now() - started) / 1000)),
            1000,
        );
        return () => clearInterval(t);
    }, [busy, started]);
    async function task(label: string, fn: () => Promise<void>) {
        setBusy(label);
        setProgress("");
        setCompleted(0);
        setError("");
        setStarted(Date.now());
        setElapsed(0);
        try {
            await fn();
        } catch (e) {
            setError(e instanceof Error ? e.message : String(e));
        } finally {
            setBusy("");
        }
    }
    function edit(s: string) {
        setDsl(s);
        setApproved(null);
        setValidation("");
        setLearned("");
    }
    function loadTemplate(k: keyof typeof templates) {
        setPromptCosts(null);
        edit(JSON.stringify(templates[k], null, 2));
        setParsed(null);
        setError("");
    }
    async function approve() {
        await task("Validating and approving strategy", async () => {
            const draft = JSON.parse(dsl);
            const fromPrompt = parsed?.status === "draft" && !!parsed.strategy;
            const res = await api<{
                valid: boolean;
                strategy: Strategy;
                learning: null | { id: number; status: string };
                interpretation_report?: ParseResult["interpretation_report"];
            }>("/api/intelligence/approve", {
                strategy: draft,
                text: fromPrompt ? text : null,
                learn: !!fromPrompt && autoLearn,
                confirmed: true,
            });
            if (!res.valid) throw new Error("Strategy not valid");
            setApproved(res.strategy);
            setDsl(JSON.stringify(res.strategy, null, 2));
            if (fromPrompt)
                setParsed((p) =>
                    p
                        ? {
                            ...p,
                            strategy: res.strategy,
                            interpretation_report: res.interpretation_report,
                        }
                        : p,
                );
            setValidation("Validated by backend and approved for simulation.");
            setLearned(
                res.learning
                    ? "Learned automatically from this approval · #" + res.learning.id
                    : "",
            );
            await refreshMemory();
        });
    }
    async function parse() {
        setPromptCosts(null);
        setDsl("");
        setApproved(null);
        setValidation("");
        setParsed(null);
        setLearned("");
        await task("Interpreting strategy", async () => {
            const costs = readPromptCosts(text);
            const r = await api<ParseResult>("/api/strategy/parse", { text });
            if (r.status === "draft" && r.strategy) {
                setPromptCosts(costs);
                if (costs.feeBps !== undefined) setFee(costs.feeBps);
                if (costs.slippageBps !== undefined) setSlip(costs.slippageBps);
            }
            setParsed(r);
            if (r.strategy) edit(JSON.stringify(r.strategy, null, 2));
            else edit("");
        });
        void refreshMemory();
    }
    const startMs = Date.parse(start + "T00:00:00Z"),
        endMs = Date.parse(end + "T00:00:00Z");
    const step = approved ? interval[approved.market.timeframe] : 0;
    const expected = step ? (endMs - startMs) / step : 0;
    function request() {
        if (!approved)
            throw new Error("Validate and approve a strategy in AI Strategy first.");
        assertPromptCosts(promptCosts, fee, slip);
        if (
            !(
                capital > 0 &&
                capital <= 1e9 &&
                fee >= 0 &&
                fee <= 100 &&
                slip >= 0 &&
                slip <= 100
            )
        )
            throw new Error("Check capital and cost limits.");
        if (
            !Number.isFinite(expected) ||
            expected < 50 ||
            expected > 250000 ||
            endMs > Date.now() ||
            !Number.isInteger(expected)
        )
            throw new Error(
                "Choose an ordered completed UTC date range with 50–250,000 execution candles. Two-year 1m is not yet supported.",
            );
        return {
            strategy: applySizing(approved, rpt),
            data: {
                source: "binance",
                start_ms: startMs,
                end_ms: endMs,
                count: expected,
            },
            settings: { initial_capital: capital, fee_bps: fee, slippage_bps: slip },
        };
    }
    async function runBacktest() {
        await task("Testing your strategy on past prices", async () => {
            const r = await api<Backtest>("/api/backtest/visual", request());
            setBacktest(r);
            setFocus(null);
            setTradePage(0);
            setTradeFilter("all");
            setHistory((h) =>
                [
                    {
                        id: Date.now(),
                        type: "Backtest",
                        name: r.strategy,
                        source: r.data_source,
                        result: r,
                        when: new Date().toLocaleString(),
                    },
                    ...h,
                ].slice(0, 12),
            );
            go("Backtesting");
        });
    }
    async function runResearch() {
        await task("Checking possible improvements", async () => {
            const r = await streamResearch(
                { ...request(), use_ai: useAI, options: DEPTH[depth] },
                (msg) => {
                    const m = msg.match(/^Completed backtest (\d+)$/);
                    if (m) setCompleted(Number(m[1]));
                    else setProgress(msg);
                },
            );
            setResearch(r);
            setHistory((h) =>
                [
                    {
                        id: Date.now(),
                        type: "Research",
                        name: r.selection.selected,
                        source: r.data_source,
                        result: r,
                        when: new Date().toLocaleString(),
                    },
                    ...h,
                ].slice(0, 12),
            );
            go("Research Lab");
        });
    }
    const filteredTrades = (backtest?.trades ?? [])
        .map((trade, index) => ({ trade, index }))
        .filter(
            ({ trade }) =>
                tradeFilter === "all" ||
                (tradeFilter === "wins"
                    ? trade.net_pnl > 0
                    : tradeFilter === "losses"
                        ? trade.net_pnl <= 0
                        : trade.direction === tradeFilter),
        );
    const selected = research?.experiments.find(
        (e) => e.id === research.selection.selected_id,
    );
    async function importResearch(file: File) {
        await task("Opening research report", async () => {
            const r = JSON.parse(await file.text()) as Research;
            if (
                !["0.4.0", "0.9.0"].includes(r.version) ||
                !r.dataset?.sha256 ||
                !Array.isArray(r.experiments) ||
                !Array.isArray(r.ranking) ||
                !r.ranking.every((id) =>
                    r.experiments.some(
                        (e) => e.id === id && e.validation && e.development && e.strategy,
                    ),
                ) ||
                !r.experiments.some((e) => e.id === r.selection?.selected_id) ||
                !r.robustness?.checks ||
                !Array.isArray(r.walk_forward?.folds) ||
                !Array.isArray(r.cost_stress?.scenarios) ||
                !Array.isArray(r.sensitivity?.neighbors) ||
                !r.sensitivity.baseline ||
                !r.monte_carlo?.status ||
                !r.final_holdout?.selected_only ||
                !r.report ||
                !Array.isArray(r.diagnostics)
            )
                throw new Error(
                    "Select a complete research JSON file, not the abbreviated terminal output.",
                );
            delete r.report.html;
            if (
                r.version === "0.9.0" &&
                (!r.analyst?.comparisons?.holdout ||
                    !r.analyst?.comparisons?.validation ||
                    !r.analyst?.comparisons?.development ||
                    !Array.isArray(r.analyst?.findings) ||
                    !Array.isArray(r.analyst?.limitations))
            )
                throw new Error("Incomplete analyst report");
            setResearch(r);
            setHistory((h) =>
                [
                    {
                        id: Date.now(),
                        type: "Imported research",
                        name: r.selection.selected,
                        source: r.data_source,
                        result: r,
                        when: new Date().toLocaleString(),
                    },
                    ...h,
                ].slice(0, 12),
            );
            go("Research Lab");
        });
    }
    function exportRun(r: Backtest | Research) {
        if ("chart" in r) {
            const { chart, trade_evidence, ...rest } = r;
            download("quantcritic-backtest.json", rest);
        } else download("quantcritic-research.json", r);
    }
    const [checked, setChecked] = useState(false);
    useEffect(() => setChecked(false), [dsl, text]);
    let draft: Strategy | null = null;
    try {
        const v = JSON.parse(dsl);
        if (v?.market?.symbol && v?.market?.timeframe) draft = v;
    } catch { }
    const labels: Record<Page, string> = {
        Overview: "Home",
        "AI Strategy": "Build strategy",
        Backtesting: "Test strategy",
        "Research Lab": "Improve strategy",
        "Risk & Robustness": "Risk check",
        "Run History": "My results",
    };
    const subtitles: Record<Page, string> = {
        Overview: "Understand your trading idea before putting money at risk.",
        "AI Strategy": "Describe how you trade. Check the rules we understood.",
        Backtesting: "See what would have happened with your rules on past prices.",
        "Research Lab":
            "Find weaknesses, test possible changes and check whether they hold up.",
        "Risk & Robustness": "Understand how fragile the historical results are.",
        "Run History": "Reopen or export your completed analysis.",
    };
    function example(s: string) {
        setPromptCosts(null);
        setText(s);
        setParsed(null);
        edit("");
        setChecked(false);
    }
    const settings = (
        <Panel
            title="Test settings"
            sub="Real Binance USD-M USDT futures history, fetched on demand."
        >
            <div className="formgrid">
                <label>
                    Market data
                    <input value="Binance Futures · real history" readOnly />
                </label>
                <label>
                    Asset
                    <input
                        value={approved?.market.symbol ?? "Choose in Build strategy"}
                        readOnly
                    />
                </label>
                <label>
                    Starting balance ($)
                    <input
                        type="number"
                        min="1"
                        value={capital}
                        disabled={!!busy}
                        onChange={(e) => setCapital(+e.target.value)}
                    />
                </label>
                <label>
                    From (UTC)
                    <input
                        type="date"
                        value={start}
                        disabled={!!busy}
                        onChange={(e) => setStart(e.target.value)}
                    />
                </label>
                <label>
                    Until (exclusive, UTC)
                    <input
                        type="date"
                        value={end}
                        disabled={!!busy}
                        onChange={(e) => setEnd(e.target.value)}
                    />
                </label>
            </div>
            <SizingControl
                rpt={rpt}
                onRpt={setRpt}
                capital={capital}
                disabled={!!busy}
            />
            <details open>
                <summary>
                    Trading costs · {fmt(fee / 100, 3)}% fee + {fmt(slip / 100, 3)}% price
                    allowance per fill
                </summary>
                <div className="formgrid">
                    <label>
                        Exchange fee (%)
                        <input
                            type="number"
                            min="0"
                            max="1"
                            step="0.005"
                            disabled={!!busy}
                            value={fee / 100}
                            onChange={(e) =>
                                setFee(Math.round(+e.target.value * 100000) / 1000)
                            }
                        />
                    </label>
                    <label>
                        Price allowance / slippage (%)
                        <input
                            type="number"
                            min="0"
                            max="1"
                            step="0.005"
                            disabled={!!busy}
                            value={slip / 100}
                            onChange={(e) =>
                                setSlip(Math.round(+e.target.value * 100000) / 1000)
                            }
                        />
                    </label>
                </div>
                <p className="muted">
                    Applied on entry and exit. Futures funding is not included.{" "}
                    {describeCosts({ fee_bps: fee, slippage_bps: slip })}
                </p>
            </details>
            {/* {promptCosts &&
                (promptCosts.feeBps !== undefined ||
                    promptCosts.slippageBps !== undefined) && (
                    <div className="parse-info">
                        <b>Costs specified in your strategy prompt</b>
                        <p>
                            {promptCosts.feeBps !== undefined
                                ? `Fee ${promptCosts.feeBps / 100}% per fill. `
                                : "Fee uses test settings. "}
                            {promptCosts.slippageBps !== undefined
                                ? `Slippage ${promptCosts.slippageBps / 100}% per fill.`
                                : "Slippage uses test settings."}
                        </p>
                        <button
                            className="secondary"
                            disabled={!!busy}
                            onClick={() => {
                                if (promptCosts.feeBps !== undefined)
                                    setFee(promptCosts.feeBps);
                                if (promptCosts.slippageBps !== undefined)
                                    setSlip(promptCosts.slippageBps);
                            }}
                        >
                            Restore prompt costs
                        </button>
                    </div>
                )} */}
            <p className="muted tiny">{`${expected > 0 ? expected.toLocaleString() : "—"} candles expected · data fetched on demand. Limit 250,000 candles per run.`}</p>
        </Panel>
    );
    const approvedCard = (
        <div className="current-strategy">
            <small>STRATEGY FOR NEXT RUN</small>
            <b>{approved?.name ?? "No approved strategy"}</b>
            <p>
                {approved
                    ? `${approved.market.symbol} · ${approved.market.timeframe} · ${approved.direction === "both" ? "Buy & sell" : (approved.direction ?? "long")}`
                    : "Create and approve your rules first."}
            </p>
            <button className="textbtn" onClick={() => go("AI Strategy")}>
                {approved ? "Review rules" : "Build a strategy"}{" "}
                <ArrowRight size={15} />
            </button>
        </div>
    );
    const reportMeta = (r: Backtest | Research) => (
        <div className="result-meta">
            <div>
                <span
                    className={"tag " + (r.data_source === "demo" ? "warn" : "neutral")}
                >
                    {r.data_source === "demo"
                        ? "Practice data — not market evidence"
                        : "Historical market data"}
                </span>
                <b>
                    {"chart" in r
                        ? r.strategy
                        : (r.experiments.find((e) => e.id === "original")?.strategy.name ??
                            r.selection.selected)}
                </b>
                <small>
                    {r.dataset.timeframe} · {date(r.dataset.start_ms).slice(0, 10)} to{" "}
                    {date(r.dataset.end_ms_exclusive).slice(0, 10)} (exclusive)
                </small>
            </div>
            <div className="report-actions">
                <button className="secondary" onClick={() => exportRun(r)}>
                    <Download size={16} /> Save data
                </button>
                {"chart" in r && (
                    <button className="secondary" onClick={() => saveBacktestReport(r)}>
                        <Download size={16} /> Full report
                    </button>
                )}
                {"chart" in r && r.run_request && (
                    <button
                        className="secondary"
                        onClick={() => download("quantcritic-request.json", r.run_request)}
                    >
                        Save exact request
                    </button>
                )}
            </div>
        </div>
    );
    const signals = (items: Signal[]) => (
        <div className="signal-grid">
            {items.map((s, i) => (
                <div className={"signal-card " + s.tone} key={i}>
                    <span>{s.label}</span>
                    <strong>{s.value}</strong>
                    <p>{s.detail}</p>
                </div>
            ))}
        </div>
    );
    const market = (m: Metric) => (
        <div className="market-list">
            {regimes(m).length ? (
                regimes(m).map((r) => (
                    <div className="market-row" key={r.name}>
                        <div>
                            <b>{marketName(r.name)}</b>
                            <small>
                                {r.trades} trades ·{" "}
                                {r.trades < 10
                                    ? "Limited sample"
                                    : `${money(r.net_pnl / r.trades)} average per trade`}
                            </small>
                        </div>
                        <strong className={tone(r.net_pnl)}>{money(r.net_pnl)}</strong>
                    </div>
                ))
            ) : (
                <p className="muted">No market breakdown available.</p>
            )}
            <small>
                Market type is estimated at entry; these results describe associations,
                not proven causes.
            </small>
        </div>
    );
    const changes = research?.experiments.filter((e) => e.hypothesis) ?? [];
    const researchOriginal = research?.experiments.find(
        (e) => e.id === "original",
    );
    const h = research?.final_holdout.selected_only,
        originalH = research?.final_holdout.original;
    const reviewVariant = (strategy: Strategy) => {
        edit(JSON.stringify(strategy, null, 2));
        setParsed(null);
        setChecked(false);
        go("AI Strategy");
    };
    return (
        <div className="app trader-app">
            <aside className={mobile ? "sidebar open" : "sidebar"}>
                <div className="brand">
                    <div className="brandmark">
                        <Activity size={24} />
                    </div>
                    <div>
                        <b>
                            QuantCritic<span> AI</span>
                        </b>
                        <small>TRADER WORKSPACE</small>
                    </div>
                </div>
                <p className="navlabel">YOUR WORKSPACE</p>
                <nav>
                    {pages.map((p) => (
                        <button
                            key={p.name}
                            className={page === p.name ? "nav active" : "nav"}
                            onClick={() => go(p.name)}
                        >
                            <p.icon size={19} />
                            {labels[p.name]}
                            {page === p.name && <span className="navdot" />}
                        </button>
                    ))}
                </nav>
                <div className="sidefoot">
                    <div className="status">
                        <span
                            className={healthState === "Connected" ? "dot online" : "dot"}
                        />
                        {healthState === "Connected" ? "Engine ready" : healthState}
                    </div>
                    <small>Research only · No live orders</small>
                    <small>
                        Trader Edition ·{" "}
                        {health?.version
                            ? `v${health.version} engine`
                            : "Engine version unavailable"}
                    </small>
                </div>
            </aside>
            <main>
                <header className="topbar">
                    <button
                        className="iconbtn mobile"
                        aria-label="Menu"
                        onClick={() => setMobile(!mobile)}
                    >
                        <Menu />
                    </button>
                    <div className="breadcrumb">
                        Workspace <span>/</span> {labels[page]}
                    </div>
                    <div className="topright">
                        <button
                            className={"view-switch " + (!advanced ? "chosen" : "")}
                            onClick={() => setAdvanced(false)}
                            aria-pressed={!advanced}
                        >
                            Simple
                        </button>
                        <button
                            className={"view-switch " + (advanced ? "chosen" : "")}
                            onClick={() => setAdvanced(true)}
                            aria-pressed={advanced}
                        >
                            Advanced
                        </button>
                        <button
                            className="iconbtn"
                            aria-label="Refresh backend status"
                            onClick={checkHealth}
                        >
                            <RefreshCw size={17} />
                        </button>
                    </div>
                </header>
                <div className="content">
                    <div className="pagehead">
                        <div>
                            <p className="eyebrow">QUANTCRITIC AI / YOUR TRADING JOURNEY</p>
                            <h1>{labels[page]}</h1>
                            <p>{subtitles[page]}</p>
                        </div>
                    </div>
                    {busy && (
                        <div className="busy" role="status">
                            <span className="spinner" />
                            <div>
                                <b>{busy}</b>
                                <small>
                                    {elapsed}s elapsed ·{" "}
                                    {advanced && busy === "Checking possible improvements"
                                        ? `${completed} completed backtests · ${progress}`
                                        : "Working with the research engine. Keep this tab open."}
                                </small>
                            </div>
                        </div>
                    )}
                    {error && (
                        <div className="error" role="alert">
                            <CircleAlert size={20} />
                            <div>
                                <b>We could not complete this step</b>
                                <pre>{error}</pre>
                            </div>
                            <button
                                className="iconbtn"
                                onClick={() => setError("")}
                                aria-label="Dismiss error"
                            >
                                ×
                            </button>
                        </div>
                    )}
                    {page === "Overview" && (
                        <>
                            <div className="welcome">
                                <div>
                                    <p className="eyebrow">YOUR IDEA. REAL EVIDENCE.</p>
                                    <h2>
                                        Know your strategy.
                                        <br />
                                        Before you trade it.
                                    </h2>
                                    <p>
                                        Describe your rules, see the historical outcome, and find
                                        out whether changes actually help. No coding needed.
                                    </p>
                                    <button
                                        className="primary"
                                        onClick={() => go(approved ? "Backtesting" : "AI Strategy")}
                                    >
                                        {approved
                                            ? "Test your strategy"
                                            : "Start with a trading idea"}{" "}
                                        <ArrowRight size={17} />
                                    </button>
                                </div>
                                <div className="welcome-art" aria-hidden="true">
                                    <Activity size={96} strokeWidth={1.2} />
                                    <div>
                                        BUILD <span>→</span> TEST <span>→</span> IMPROVE
                                    </div>
                                </div>
                            </div>
                            <div className="journey-grid">
                                {(
                                    [
                                        {
                                            p: "AI Strategy",
                                            n: "01",
                                            t: "Tell us how you trade",
                                            d: "Write your buy, sell, stop and target rules.",
                                        },
                                        {
                                            p: "Backtesting",
                                            n: "02",
                                            t: "See what happened",
                                            d: "Find out how much you made or lost on past prices.",
                                        },
                                        {
                                            p: "Research Lab",
                                            n: "03",
                                            t: "Find a better version",
                                            d: "Check weaknesses and test controlled changes.",
                                        },
                                    ] as { p: Page; n: string; t: string; d: string }[]
                                ).map((x) => (
                                    <button
                                        className="journey-card"
                                        key={x.p}
                                        onClick={() => go(x.p)}
                                    >
                                        <small>STEP {x.n}</small>
                                        <b>{x.t}</b>
                                        <p>{x.d}</p>
                                        <ArrowRight size={18} />
                                    </button>
                                ))}
                            </div>
                            {backtest && (
                                <Panel
                                    title="Your last backtest"
                                    action={
                                        <button
                                            className="secondary"
                                            onClick={() => go("Backtesting")}
                                        >
                                            Open result
                                        </button>
                                    }
                                >
                                    {reportMeta(backtest)}
                                    {signals([
                                        outcome(backtest.metrics),
                                        drawdown(backtest.metrics),
                                    ])}
                                </Panel>
                            )}
                            {research && (
                                <Panel
                                    title="Your last research"
                                    action={
                                        <button
                                            className="secondary"
                                            onClick={() => go("Research Lab")}
                                        >
                                            Open research
                                        </button>
                                    }
                                >
                                    {reportMeta(research)}
                                    {signals([researchDecision(research)])}
                                </Panel>
                            )}
                            <Panel title="What will you learn?">
                                <div className="question-grid">
                                    {[
                                        "Did my strategy make money?",
                                        "How much did my account fall?",
                                        "Which market conditions worked best?",
                                        "Where did the strategy struggle?",
                                        "What changes are worth testing?",
                                        "Did those changes hold up?",
                                    ].map((q) => (
                                        <div key={q}>
                                            <Check size={17} />
                                            {q}
                                        </div>
                                    ))}
                                </div>
                            </Panel>
                        </>
                    )}
                    {page === "AI Strategy" && (
                        <>
                            <div className="twocol studio">
                                <Panel
                                    title="1. Describe your trading rules"
                                    sub="Write as you normally speak: English, Hindi or Hinglish."
                                >
                                    <div className="templates">

                                        <button
                                            className="secondary"
                                            disabled={!!busy}
                                            onClick={() =>
                                                example(
                                                    "Backtest BTCUSDT on 1h using Binance Futures historical data from 18 November 2024 to 25 November 2026. Both long and short directions. Use completed 4h EMA 200 as a higher timeframe trend filter. Long when 1h candle closes above 4h EMA 200, EMA 20 crosses above EMA 50, and RSI 14 is above 50. Short when 1h candle closes below 4h EMA 200, EMA 20 crosses below EMA 50, and RSI 14 is below 50. Enter at next candle open. Initial stop loss 2 times ATR 14. Close 30% of original position at 1R and move stop loss to breakeven on touch. Close another 30% at 2R and lock 1R profit on touch. Close remaining 40% at 4R. One open position. Initial capital 10000 USDT. Fixed risk per trade 1% of initial capital using theoretical RPT sizing without exposure cap. Zero trading fees and zero slippage.",
                                                )
                                            }
                                        >
                                            MTF EMA & RSI
                                        </button>

                                        <button
                                            className="secondary"
                                            disabled={!!busy}
                                            onClick={() =>
                                                example(
                                                    "Backtest BTCUSDT on 15m using Binance Futures historical data from 25 November 2024 to 25 November 2026. Both long and short directions. Detect bullish and bearish Order Blocks on the completed 1h timeframe using legacy Order Block detection, swing length 5 and full wick zones. No displacement ratio or mandatory FVG filter. For long, wait for price to retest a bullish 1h Order Block on 15m within 100 candles. Require a bullish rejection candle with lower wick at least 50% of the full candle range and close above the zone. For short, wait for price to retest a bearish 1h Order Block on 15m within 100 candles. Require a bearish rejection candle with upper wick at least 50% of the full candle range and close below the zone. Retest tolerance 0.2%. Allow subsequent retests, not first touch only. Cancel long setup when a completed 1h candle closes below the Order Block low. Cancel short setup when a completed 1h candle closes above the Order Block high. Enter at next 15m candle open. Stop loss 50 USDT below bullish OB low or 50 USDT above bearish OB high. Target 4R. Move stop loss to breakeven when price touches 2R. Maximum holding period 192 execution candles. One open position. No indicators. Initial capital 10000 USDT. Fixed risk per trade 1% of initial capital using theoretical RPT sizing without exposure cap. Zero trading fees and zero slippage.",
                                                )
                                            }
                                        >
                                            MTF Order Block Rejection
                                        </button>

                                        <button
                                            className="secondary"
                                            disabled={!!busy}
                                            onClick={() =>
                                                example(
                                                    "Backtest BTCUSDT on 5m using Binance Futures historical data from 25 November 2024 to 25 November 2026. Both long and short directions. Use swing length 5 and legacy liquidity sweep and FVG detection. For long, detect a sell-side liquidity sweep, followed by bullish Change of Character within 20 candles, followed by bullish Fair Value Gap within 10 candles. Wait for FVG retest with bullish directional candle confirmation within 30 candles. For short, detect a buy-side liquidity sweep, followed by bearish Change of Character within 20 candles, followed by bearish Fair Value Gap within 10 candles. Wait for FVG retest with bearish directional candle confirmation within 30 candles. Retest tolerance 0.2%. No first-touch restriction or minimum FVG size filter. Cancel long setup if candle closes below swept low and short setup if candle closes above swept high. Enter at next candle open. Stop loss 50 USDT below swept low for long or 50 USDT above swept high for short. Target 3R. Move stop loss to breakeven on touch of 2R. Lock 1R profit when price touches 2.5R. Maximum holding period 96 candles. One open position. No indicators. Initial capital 10000 USDT. Fixed risk per trade 1% of initial capital using theoretical RPT sizing without exposure cap. Zero trading fees and zero slippage.",
                                                )
                                            }
                                        >
                                            Liquidity Sweep + CHoCH + FVG
                                        </button>

                                        <button
                                            className="secondary"
                                            disabled={!!busy}
                                            onClick={() =>
                                                example(
                                                    "Backtest ETHUSDT on 15m using Binance Futures historical data from 25 November 2024 to 25 November 2026. Both long and short directions. Use completed 4h EMA 200 as higher timeframe trend filter, 15m MACD 12 26 9, RSI 14, ATR 14 and EMA 50. Long when 15m candle closes above 4h EMA 200, MACD line crosses above signal line and RSI 14 is above 50. Short when 15m candle closes below 4h EMA 200, MACD line crosses below signal line and RSI 14 is below 50. Enter at next candle open. Initial stop loss 2 times ATR 14. Close 50% of original position at 2R and move remaining stop loss to breakeven on touch. Activate ATR trailing stop when price touches 3R, using 2 times ATR 14 measured from the favorable price extreme. Final target 6R. Exit remaining long position when candle closes below 15m EMA 50. Exit remaining short position when candle closes above 15m EMA 50. Maximum holding period 96 candles. Trade all seven days. One open position. Initial capital 10000 USDT. Fixed risk per trade 1% of initial capital using theoretical RPT sizing without exposure cap. Zero trading fees and zero slippage.",
                                                )
                                            }
                                        >
                                            MTF MACD + ATR Management
                                        </button>
                                    </div>
                                    <textarea
                                        className="prompt"
                                        aria-label="Your trading strategy"
                                        placeholder={
                                            "Example: Buy BTC when EMA 20 crosses above EMA 50 on 15m. Stop loss 1%, target 3%."
                                        }
                                        value={text}
                                        disabled={!!busy}
                                        onChange={(e) => example(e.target.value)}
                                        maxLength={8000}
                                    />
                                    <div className="actionrow">
                                        <small>
                                            Include market, entry, stop and target. Explicit per-fill
                                            fees/slippage are carried to test settings; review all
                                            settings before testing.
                                        </small>
                                        <button
                                            className="primary"
                                            onClick={parse}
                                            disabled={!!busy || text.trim().length < 5}
                                        >
                                            <Sparkles size={17} /> Understand my strategy
                                        </button>
                                    </div>
                                    {parsed && (
                                        <div className="parse-info">
                                            <b>
                                                {parsed.strategy
                                                    ? "Rules are ready to review"
                                                    : "We need more information"}
                                            </b>
                                            {parsed.questions.map((q, i) => (
                                                <p key={i}>{q}</p>
                                            ))}
                                            {parsed.questions.length > 0 && (
                                                <p>
                                                    Update your description with the answer and try again.
                                                </p>
                                            )}
                                            {parsed.assumptions.length > 0 && (
                                                <>
                                                    <h4>Assumptions to check</h4>
                                                    {parsed.assumptions.map((a, i) => (
                                                        <p key={i}>{a}</p>
                                                    ))}
                                                </>
                                            )}
                                        </div>
                                    )}
                                </Panel>
                                <Panel
                                    title="2. Check the rules we understood"
                                    sub="Nothing runs until you confirm the rules."
                                >
                                    {draft ? (
                                        <StrategyRules strategy={draft} />
                                    ) : (
                                        <Empty title="Your strategy will appear here">
                                            Write your rules and click Understand my strategy.
                                        </Empty>
                                    )}
                                    {advanced && (
                                        <>
                                            <details>
                                                <summary>Templates and editable strategy code</summary>
                                                <div className="templates">
                                                    {(
                                                        Object.keys(templates) as (keyof typeof templates)[]
                                                    ).map((k) => (
                                                        <button
                                                            className="secondary"
                                                            key={k}
                                                            disabled={!!busy}
                                                            onClick={() => loadTemplate(k)}
                                                        >
                                                            {k}
                                                        </button>
                                                    ))}
                                                </div>
                                                <textarea
                                                    className="codeeditor"
                                                    aria-label="Strategy JSON"
                                                    spellCheck={false}
                                                    value={dsl}
                                                    disabled={!!busy}
                                                    onChange={(e) => edit(e.target.value)}
                                                />
                                                <a
                                                    href="/api/strategy/schema"
                                                    target="_blank"
                                                    rel="noreferrer"
                                                >
                                                    Strategy schema
                                                </a>
                                            </details>
                                            <InterpretationReport
                                                report={parsed?.interpretation_report}
                                                strategy={draft}
                                                stale={
                                                    !!parsed?.strategy &&
                                                    dsl !== JSON.stringify(parsed.strategy, null, 2)
                                                }
                                            />
                                        </>
                                    )}
                                    {draft && !approved && (
                                        <>
                                            <label className="toggle learning-toggle">
                                                <input
                                                    type="checkbox"
                                                    checked={checked}
                                                    disabled={!!busy}
                                                    onChange={(e) => setChecked(e.target.checked)}
                                                />{" "}
                                                I reviewed the rules and assumptions.
                                            </label>
                                            <button
                                                className="primary full"
                                                disabled={
                                                    !!busy ||
                                                    !checked ||
                                                    !!parsed?.questions.length ||
                                                    !!(parsed && parsed.status !== "draft")
                                                }
                                                onClick={approve}
                                            >
                                                <Check size={17} /> Confirm strategy
                                            </button>
                                        </>
                                    )}
                                    {approved && (
                                        <>
                                            <p className="successline">
                                                <Check size={17} />
                                                {validation}
                                            </p>
                                            <button
                                                className="primary full"
                                                disabled={!!busy}
                                                onClick={() => go("Backtesting")}
                                            >
                                                Continue to test <ArrowRight size={16} />
                                            </button>
                                        </>
                                    )}
                                    <details>
                                        <summary>Learning preferences</summary>
                                        <label className="toggle">
                                            <input
                                                type="checkbox"
                                                checked={autoLearn}
                                                disabled={!!busy}
                                                onChange={(e) => setAutoLearn(e.target.checked)}
                                            />{" "}
                                            Remember approved prompt-to-rule examples on this local
                                            server
                                        </label>
                                        <p className="muted tiny">
                                            Only reviewed examples are saved. This does not train the
                                            AI model.
                                        </p>
                                        {learned && <p>{learned}</p>}
                                    </details>
                                </Panel>
                            </div>
                            {advanced && (
                                <Panel
                                    title="Interpretation system"
                                    action={
                                        <button className="secondary" onClick={refreshMemory}>
                                            Refresh
                                        </button>
                                    }
                                >
                                    <p>
                                        AI configured:{" "}
                                        {health?.ai_configured ? "Yes" : "Not verified"} · Approved
                                        examples: {memoryStats?.active_examples ?? "—"} · Memory
                                        hits: {memoryStats?.counters.memory_hits ?? "—"}
                                    </p>
                                    {approved && (
                                        <button
                                            className="secondary"
                                            onClick={() => download("strategy.json", approved)}
                                        >
                                            Export strategy JSON
                                        </button>
                                    )}
                                </Panel>
                            )}
                        </>
                    )}
                    {page === "Backtesting" && (
                        <>
                            <div className="twocol config-layout">
                                {settings}
                                <Panel title="Run a historical test">
                                    {approvedCard}
                                    <button
                                        className="primary full"
                                        onClick={runBacktest}
                                        disabled={!!busy || !approved}
                                    >
                                        <Activity size={18} /> Test my strategy
                                    </button>
                                    <p className="muted tiny">
                                        Simulation only. No real money or orders.
                                    </p>
                                </Panel>
                            </div>
                            {backtest ? (
                                <>
                                    {reportMeta(backtest)}
                                    {signals([
                                        outcome(backtest.metrics),
                                        drawdown(backtest.metrics),
                                    ])}
                                    <div className="stats four">
                                        <Stat
                                            label="Starting balance"
                                            value={money(backtest.initial_capital)}
                                        />
                                        <Stat
                                            label="Ending balance"
                                            value={money(backtest.final_capital)}
                                            kind={tone(backtest.metrics.net_profit)}
                                        />
                                        <Stat
                                            label="Winning trades"
                                            value={
                                                backtest.metrics.win_rate_pct === null
                                                    ? "—"
                                                    : fmt(backtest.metrics.win_rate_pct) + "%"
                                            }
                                            sub={`${backtest.metrics.total_trades} closed trades`}
                                        />
                                        <Stat
                                            label="Average trade result"
                                            value={money(backtest.metrics.expectancy)}
                                            kind={tone(backtest.metrics.expectancy)}
                                        />
                                    </div>
                                    <SizingOverview summary={backtest.metrics.position_sizing} />
                                    <Panel
                                        title="How your account changed"
                                        sub="Account value during the historical test."
                                    >
                                        <Curve
                                            rows={backtest.equity}
                                            field="equity"
                                            label="Account equity"
                                        />
                                    </Panel>
                                    <div className="twocol">
                                        <Panel
                                            title="Which market worked best?"
                                            sub="Net profit or loss by market type."
                                        >
                                            {market(backtest.metrics)}
                                        </Panel>
                                        <Panel
                                            title="Where did it struggle?"
                                            sub="Observed problems, not proven causes."
                                        >
                                            {observations(backtest.metrics).length ? (
                                                signals(observations(backtest.metrics))
                                            ) : (
                                                <p>
                                                    No simple warning was triggered. This does not prove
                                                    the strategy is reliable.
                                                </p>
                                            )}
                                        </Panel>
                                    </div>
                                    <div className="next-action">
                                        <div>
                                            <h3>Can the rules work better?</h3>
                                            <p>Test controlled changes instead of guessing.</p>
                                        </div>
                                        <button
                                            className="primary"
                                            onClick={() => go("Research Lab")}
                                        >
                                            Explore improvements <ArrowRight size={17} />
                                        </button>
                                    </div>
                                    <Panel
                                        title="Trade history"
                                        sub="Open any trade to see when and where it entered and exited."
                                        action={
                                            <select
                                                aria-label="Filter trades"
                                                value={tradeFilter}
                                                onChange={(e) => {
                                                    setTradeFilter(e.target.value);
                                                    setTradePage(0);
                                                    setFocus(null);
                                                }}
                                            >
                                                <option value="all">All trades</option>
                                                <option value="wins">Winners</option>
                                                <option value="losses">Losses / flat</option>
                                                <option value="long">Buy</option>
                                                <option value="short">Sell</option>
                                            </select>
                                        }
                                    >
                                        {focus && (
                                            <TradeInspector
                                                key={backtest.trades.indexOf(focus)}
                                                result={backtest}
                                                trade={focus}
                                                index={backtest.trades.indexOf(focus)}
                                                onClose={() => setFocus(null)}
                                            />
                                        )}
                                        <div className="tablewrap">
                                            <table className="trade-journal">
                                                <thead>
                                                    <tr>
                                                        <th>Trade / chart</th>
                                                        <th>Direction</th>
                                                        <th>Entry / exit</th>
                                                        <th>Stop / target</th>
                                                        <th>Result</th>
                                                        {advanced && (
                                                            <>
                                                                <th>Quantity</th>
                                                                <th>Fees / R</th>
                                                            </>
                                                        )}
                                                    </tr>
                                                </thead>
                                                <tbody>
                                                    {filteredTrades
                                                        .slice(tradePage * 20, tradePage * 20 + 20)
                                                        .map(({ trade: t, index }) => (
                                                            <tr
                                                                key={index}
                                                                className={focus === t ? "chosen" : ""}
                                                            >
                                                                <td>
                                                                    <span className="print-trade-id">
                                                                        #{index + 1} · {date(t.entry_timestamp)}
                                                                    </span>
                                                                    <button
                                                                        className="trade-preview-button"
                                                                        onClick={() => setFocus(t)}
                                                                    >
                                                                        <TradeSnapshot
                                                                            result={backtest}
                                                                            trade={t}
                                                                            index={index}
                                                                        />
                                                                        <span>
                                                                            #{index + 1} · {date(t.entry_timestamp)}
                                                                        </span>
                                                                        <small>View trade ↗</small>
                                                                    </button>
                                                                </td>
                                                                <td>
                                                                    {t.direction === "long"
                                                                        ? "Buy / long"
                                                                        : "Sell / short"}
                                                                    <small>{exitLabel(t)}</small>
                                                                </td>
                                                                <td>
                                                                    {fmt(t.entry)}
                                                                    <small>Exit {fmt(t.exit)}</small>
                                                                </td>
                                                                <td>
                                                                    {fmt(t.stop)}
                                                                    <small>
                                                                        {t.target === null
                                                                            ? "No fixed final target"
                                                                            : `Target ${fmt(t.target)}`}
                                                                    </small>
                                                                </td>
                                                                <td className={tone(t.net_pnl)}>
                                                                    <b>{money(t.net_pnl)}</b>
                                                                </td>
                                                                {advanced && (
                                                                    <>
                                                                        <td>{fmt(t.quantity, 6)}</td>
                                                                        <td>
                                                                            {money(t.fees)}
                                                                            <small>{fmt(t.r_multiple)}R</small>
                                                                        </td>
                                                                    </>
                                                                )}
                                                            </tr>
                                                        ))}
                                                </tbody>
                                            </table>
                                            {!filteredTrades.length && <p>No matching trades.</p>}
                                        </div>
                                        <div className="actionrow">
                                            <button
                                                className="secondary"
                                                disabled={!tradePage}
                                                onClick={() => {
                                                    setTradePage((p) => p - 1);
                                                    setFocus(null);
                                                }}
                                            >
                                                Previous
                                            </button>
                                            <small>
                                                {tradePage + 1} /{" "}
                                                {Math.max(1, Math.ceil(filteredTrades.length / 20))}{" "}
                                                pages
                                            </small>
                                            <button
                                                className="secondary"
                                                disabled={(tradePage + 1) * 20 >= filteredTrades.length}
                                                onClick={() => {
                                                    setTradePage((p) => p + 1);
                                                    setFocus(null);
                                                }}
                                            >
                                                Next
                                            </button>
                                        </div>
                                    </Panel>
                                    {advanced && (
                                        <>
                                            <DatasetInfo
                                                d={backtest.dataset}
                                                source={backtest.data_source}
                                            />
                                            <Panel title="Detailed performance">
                                                <Metrics m={backtest.metrics} />
                                                <Curve
                                                    rows={backtest.equity}
                                                    field="drawdown_pct"
                                                    label="Drawdown percent"
                                                />
                                            </Panel>
                                            <Panel title="Market chart">
                                                <CandleChart result={backtest} focus={null} />
                                            </Panel>
                                            <Panel title="Engine diagnostics">
                                                <Diagnostics rows={backtest.diagnostics} />
                                            </Panel>
                                        </>
                                    )}
                                </>
                            ) : (
                                <Panel title="Your results">
                                    <Empty title="Ready when you are">
                                        Approve a strategy and run a historical test.
                                    </Empty>
                                </Panel>
                            )}
                        </>
                    )}
                    {page === "Research Lab" && (
                        <>
                            <div className="twocol config-layout research-config">
                                {settings}
                                <Panel
                                    title="Improve my strategy"
                                    sub="Choose how many alternative rules to test. Results are compared on a later period."
                                >
                                    {approvedCard}
                                    <div
                                        className="depth-options"
                                        role="group"
                                        aria-label="Research depth"
                                    >
                                        {(["Low", "Medium", "High"] as Level[]).map((l) => (
                                            <button
                                                key={l}
                                                disabled={!!busy}
                                                className={
                                                    "depth-option " + (depth === l ? "chosen" : "")
                                                }
                                                aria-pressed={depth === l}
                                                onClick={() => setDepth(l)}
                                            >
                                                <b>{l}</b>
                                                <span>
                                                    {l === "Low"
                                                        ? "Quick review"
                                                        : l === "Medium"
                                                            ? "Balanced analysis"
                                                            : "Deeper investigation"}
                                                </span>
                                                {depth === l && <Check size={16} />}
                                            </button>
                                        ))}
                                    </div>
                                    {advanced && (
                                        <div className="parse-info">
                                            <p>
                                                {DEPTH[depth].experiments} requested experiments ·{" "}
                                                {DEPTH[depth].folds} folds · {DEPTH[depth].simulations}{" "}
                                                simulations · min {DEPTH[depth].min_trades} trades
                                            </p>
                                            <label className="toggle">
                                                <input
                                                    type="checkbox"
                                                    checked={useAI}
                                                    disabled={!!busy}
                                                    onChange={(e) => setUseAI(e.target.checked)}
                                                />{" "}
                                                Use AI hypotheses (fallback available)
                                            </label>
                                        </div>
                                    )}
                                    {!!approved?.schedule && (
                                        <p className="notice">
                                            Scheduled research tests explicit UTC signal-time and
                                            protective-distance alternatives. The original calendar,
                                            sizing and direction stay unchanged.
                                        </p>
                                    )}
                                    <button
                                        className="primary full"
                                        disabled={!!busy || !approved}
                                        onClick={runResearch}
                                    >
                                        <FlaskConical size={18} /> Find possible improvements
                                    </button>
                                    <p className="muted tiny">
                                        {!!approved?.schedule
                                            ? "Scheduled alternatives are single-rule experiments. Review any selected change before adopting it."
                                            : "Tests focus on your strategy’s existing parameters, setup and exits. The original remains unchanged."}{" "}
                                        You decide whether to adopt a change.
                                    </p>
                                </Panel>
                            </div>
                            {research && h ? (
                                <>
                                    {reportMeta(research)}
                                    <TraderResearchSummary
                                        research={research}
                                        busy={!!busy}
                                        onReview={reviewVariant}
                                        onRisk={() => go("Risk & Robustness")}
                                        onExport={() => exportRun(research)}
                                    />
                                    {advanced && (
                                        <>
                                            <DatasetInfo
                                                d={research.dataset}
                                                source={research.data_source}
                                            />
                                            {research.analyst && (
                                                <ResearchReview
                                                    research={research}
                                                    onExport={() => exportRun(research)}
                                                    onRisk={() => go("Risk & Robustness")}
                                                    onReview={() =>
                                                        selected && reviewVariant(selected.strategy)
                                                    }
                                                    busy={!!busy}
                                                />
                                            )}
                                            <Panel title="Detailed experiment comparisons">
                                                <Bars
                                                    rows={research.ranking.map((id) => {
                                                        const e = research.experiments.find(
                                                            (x) => x.id === id,
                                                        )!;
                                                        return {
                                                            label: hypothesisLabel(e.hypothesis),
                                                            value: e.validation.total_trades
                                                                ? e.validation.net_return_pct
                                                                : null,
                                                        };
                                                    })}
                                                />
                                                <div className="tablewrap">
                                                    <table>
                                                        <thead>
                                                            <tr>
                                                                <th>Experiment</th>
                                                                <th>Development</th>
                                                                <th>Validation</th>
                                                                <th>Drawdown</th>
                                                                <th>Trades</th>
                                                                <th>Decision</th>
                                                            </tr>
                                                        </thead>
                                                        <tbody>
                                                            {research.experiments.map((e) => (
                                                                <tr key={e.id}>
                                                                    <td>{hypothesisLabel(e.hypothesis)}</td>
                                                                    <td>{pct(e.development.net_return_pct)}</td>
                                                                    <td>{pct(e.validation.net_return_pct)}</td>
                                                                    <td>{fmt(e.validation.max_drawdown_pct)}%</td>
                                                                    <td>{e.validation.total_trades}</td>
                                                                    <td>
                                                                        {e.selected
                                                                            ? "Selected"
                                                                            : e.rejection_reasons
                                                                                .map(human)
                                                                                .join("; ") || "Not selected"}
                                                                    </td>
                                                                </tr>
                                                            ))}
                                                        </tbody>
                                                    </table>
                                                </div>
                                                <details>
                                                    <summary>
                                                        Research settings, timings and screening
                                                    </summary>
                                                    <pre className="jsonview">
                                                        {JSON.stringify(
                                                            {
                                                                screening: research.hypothesis_screening,
                                                                performance: research.performance,
                                                                evaluations:
                                                                    research.report.backtest_evaluations,
                                                                selection: research.selection,
                                                                proposal: research.proposal_source,
                                                                warning: research.warning,
                                                            },
                                                            null,
                                                            2,
                                                        )}
                                                    </pre>
                                                </details>
                                            </Panel>
                                        </>
                                    )}
                                </>
                            ) : (
                                <Panel title="Your improvement report">
                                    <Empty title="Ready to investigate">
                                        Run research to find observed weaknesses, controlled changes
                                        and the final comparison.
                                    </Empty>
                                </Panel>
                            )}
                        </>
                    )}
                    {page === "Risk & Robustness" &&
                        (research ? (
                            <>
                                {reportMeta(research)}
                                <Panel
                                    title="How much confidence should I have?"
                                    sub="These are separate historical evidence checks. High risk is bad; high stability is encouraging. No level predicts future profit."
                                >
                                    {signals(riskSignals(research))}
                                    <details>
                                        <summary>How the levels are assigned</summary>
                                        <p>
                                            Historical account risk uses the final-test peak-to-trough
                                            drop: Low ≤10%, Medium above 10% through 20%, High above
                                            20%. Stability is High when all usable earlier test
                                            periods are profitable, Medium when at least half are
                                            profitable, Low otherwise. Cost resistance is High when
                                            all scenarios are profitable, Medium when some are
                                            profitable, Low when none are profitable. Alternative
                                            trade path loss risk is Low below 20%, Medium from 20% to
                                            below 50%, High from 50%. Checklist is High when all
                                            checks pass, Medium when at least half pass, Low
                                            otherwise. Missing or unsupported data is labeled
                                            separately. These are presentation heuristics, not
                                            investment ratings.
                                        </p>
                                    </details>
                                </Panel>
                                <Panel title="What to keep in mind">
                                    <p>
                                        Past data, estimated market types and simulated fills cannot
                                        guarantee future outcomes. A historical maximum loss is not
                                        a limit on future loss. Fees and slippage are modeled;
                                        futures funding is not.
                                    </p>
                                    <button
                                        className="textbtn"
                                        onClick={() => go("Research Lab")}
                                    >
                                        Back to improvement report <ArrowRight size={16} />
                                    </button>
                                </Panel>
                                {advanced && (
                                    <>
                                        <Panel
                                            title="Detailed robustness checklist"
                                            sub={research.robustness.warning}
                                        >
                                            {Object.entries(research.robustness.checks).map(
                                                ([k, v]) => (
                                                    <div key={k} className="checkrow">
                                                        <span>{human(k)}</span>
                                                        <b>{v ? "Pass" : "Fail"}</b>
                                                    </div>
                                                ),
                                            )}
                                        </Panel>
                                        <Panel
                                            title="Walk-forward analysis"
                                            sub={research.walk_forward.warning}
                                        >
                                            <Bars
                                                rows={research.walk_forward.folds.map((f) => ({
                                                    label: `Fold ${f.fold}`,
                                                    value: f.test_metrics.net_return_pct,
                                                }))}
                                            />
                                            <div className="tablewrap">
                                                <table>
                                                    <thead>
                                                        <tr>
                                                            <th>Fold</th>
                                                            <th>Start UTC</th>
                                                            <th>Selected</th>
                                                            <th>Test return</th>
                                                            <th>Original</th>
                                                            <th>Trades</th>
                                                        </tr>
                                                    </thead>
                                                    <tbody>
                                                        {research.walk_forward.folds.map((f) => (
                                                            <tr key={f.fold}>
                                                                <td>{f.fold}</td>
                                                                <td>{date(f.test_start_timestamp)}</td>
                                                                <td>{f.selected_id}</td>
                                                                <td>{pct(f.test_metrics.net_return_pct)}</td>
                                                                <td>{pct(f.original_test.net_return_pct)}</td>
                                                                <td>{f.test_metrics.total_trades}</td>
                                                            </tr>
                                                        ))}
                                                    </tbody>
                                                </table>
                                            </div>
                                        </Panel>
                                        <div className="twocol">
                                            <Panel title="Monte Carlo">
                                                <pre className="jsonview">
                                                    {JSON.stringify(research.monte_carlo, null, 2)}
                                                </pre>
                                            </Panel>
                                            <Panel title="Cost stress tests">
                                                <Bars
                                                    rows={research.cost_stress.scenarios.map((s) => ({
                                                        label: human(s.scenario),
                                                        value: s.metrics?.net_return_pct ?? null,
                                                    }))}
                                                />
                                            </Panel>
                                        </div>
                                        <Panel
                                            title="Parameter sensitivity"
                                            sub={`Target: ${research.sensitivity.strategy_id}; not used for selection.`}
                                        >
                                            <Bars
                                                rows={[
                                                    {
                                                        label: "Baseline",
                                                        value: research.sensitivity.baseline.net_return_pct,
                                                    },
                                                    ...research.sensitivity.neighbors.map((n) => ({
                                                        label: `${n.hypothesis.indicator} ${n.hypothesis.threshold ?? n.hypothesis.period}`,
                                                        value: n.metrics.net_return_pct,
                                                    })),
                                                ]}
                                            />
                                        </Panel>
                                    </>
                                )}
                            </>
                        ) : (
                            <Panel title="Risk check">
                                <Empty
                                    title="No research result yet"
                                    action={
                                        <button
                                            className="primary"
                                            onClick={() => go("Research Lab")}
                                        >
                                            Open improvement research
                                        </button>
                                    }
                                >
                                    Run a research analysis to see stability, cost resistance and
                                    historical risk.
                                </Empty>
                            </Panel>
                        ))}
                    {page === "Run History" && (
                        <Panel
                            title="Completed tests and research"
                            sub="Results are kept for this browser session. Save a report to retain it."
                            action={
                                <label className="secondary filelabel">
                                    Import research JSON
                                    <input
                                        type="file"
                                        accept="application/json,.json"
                                        disabled={!!busy}
                                        onChange={(e) => {
                                            const f = e.target.files?.[0];
                                            e.target.value = "";
                                            if (f) void importResearch(f);
                                        }}
                                    />
                                </label>
                            }
                        >
                            {history.length ? (
                                <div className="idea-list">
                                    {history.map((h) => (
                                        <article key={h.id}>
                                            <div>
                                                <small>
                                                    {h.type} · {h.when} · {h.source}
                                                </small>
                                                <b>{h.name}</b>
                                                <p>
                                                    {"chart" in h.result
                                                        ? outcome(h.result.metrics).value
                                                        : researchDecision(h.result).value}
                                                </p>
                                            </div>
                                            <div>
                                                <button
                                                    className="secondary"
                                                    onClick={() => {
                                                        if ("chart" in h.result) {
                                                            setBacktest(h.result);
                                                            setFocus(null);
                                                            setTradePage(0);
                                                            setTradeFilter("all");
                                                            go("Backtesting");
                                                        } else {
                                                            setResearch(h.result);
                                                            go("Research Lab");
                                                        }
                                                    }}
                                                >
                                                    Open
                                                </button>
                                                <button
                                                    className="textbtn"
                                                    onClick={() => exportRun(h.result)}
                                                >
                                                    <Download size={15} /> Save
                                                </button>
                                            </div>
                                        </article>
                                    ))}
                                </div>
                            ) : (
                                <Empty title="No completed runs yet">
                                    Your successful tests and research reports appear here.
                                </Empty>
                            )}
                        </Panel>
                    )}
                    <footer>
                        QuantCritic AI · Historical simulation only · No live orders ·
                        Futures funding costs not modeled
                    </footer>
                </div>
            </main>
        </div>
    );
}
createRoot(document.getElementById("root")!).render(
    <React.StrictMode>
        <App />
    </React.StrictMode>,
);
