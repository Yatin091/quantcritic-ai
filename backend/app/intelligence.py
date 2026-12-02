"""Local-first strategy interpretation and explicitly approved, versioned memory.
No model weights, market candles, generated executable code or live orders are stored.
"""

from __future__ import annotations
import hashlib
import json
import os
import re
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Literal
from fastapi import APIRouter
from pydantic import Field, ValidationError
from .schemas import Strategy, StrictModel
from .flexible import flexible_strategy
from .strategy_titles import professional_title
from .language import normalize_user_language
from .corrections import resolve
from .semantic_audit import assert_consistent, preflight, audit

REVISION = "v1.0.0-dsl-v1"
BASE = Path(__file__).resolve().parent.parent
LOCAL_EMA = (
    "Backtest BTCUSDT on 15m. LONG only. Close above EMA(200). RSI(14) crosses above 40. "
    "Stop loss 0.5%. Take profit 3R. Account risk 1%. Max exposure 1x. Next candle open."
)
LOCAL_SCHEDULE = (
    "Backtest BTCUSDT on 5m. Daily UTC candle at 00:00. Bullish long, bearish short, doji skip. "
    "Stop loss 2000 ticks. Take profit 6000 ticks. Account risk 1%. Max exposure 1x. "
    "One trade per UTC day. One open position. Next candle open."
)
LOCAL_CROSSOVER = (
    "Backtest BTCUSDT on 15m. LONG only. EMA(20) crosses above EMA(50). "
    "Stop loss 1%. Take profit 3R. Account risk 1%. Max exposure 1x. Next candle open."
)
NUM = r"\d+(?:\.\d+)?"
HEADER = r"backtest (?P<symbol>[a-z0-9]{3,20}usdt) on (?P<tf>1m|5m|15m|30m|1h|4h|1d)\. "
TAIL = rf"account risk (?P<risk>{NUM})%\. max exposure (?P<cap>{NUM})x\. "
EMA = re.compile(
    HEADER
    + rf"(?P<direction>long|short) only\. close (?P<side>above|below) ema\((?P<ema>\d+)\)\. rsi\((?P<rsi>\d+)\) crosses (?P<cross>above|below) (?P<threshold>{NUM})\. stop loss (?P<sl>{NUM})%\. take profit (?P<rr>{NUM})r\. "
    + TAIL
    + r"next candle open\."
)
CROSS = re.compile(
    HEADER
    + rf"(?P<direction>long|short) only\. ema\((?P<fast>\d+)\) crosses (?P<cross>above|below) ema\((?P<slow>\d+)\)\. stop loss (?P<sl>{NUM})%\. take profit (?P<rr>{NUM})r\. "
    + TAIL
    + r"next candle open\."
)
SCHEDULE = re.compile(
    HEADER
    + rf"daily utc candle at (?P<time>\d{{2}}:\d{{2}})\. bullish long, bearish short, doji skip\. stop loss (?P<sl>{NUM}) ticks\. take profit (?P<tp>{NUM}) ticks\. "
    + TAIL
    + r"one trade per utc day\. one open position\. next candle open\."
)


def _key(text):
    # Exact text, except leading/trailing whitespace. No similarity-based reuse.
    return hashlib.sha256(text.strip().encode("utf-8")).hexdigest()


def _canonical(strategy):
    return json.dumps(
        Strategy.model_validate(strategy).model_dump(mode="json"),
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )


def local_strategy(text):
    """Full-match controlled English only. Extra instructions never get silently dropped."""
    text = " ".join(text.strip().lower().split())
    for pattern, kind in (
        (EMA, "pullback"),
        (CROSS, "crossover"),
        (SCHEDULE, "scheduled"),
    ):
        match = pattern.fullmatch(text)
        if not match:
            continue
        g = match.groupdict()
        d = {
            "name": "Local " + kind + " strategy",
            "market": {"symbol": g["symbol"].upper(), "timeframe": g["tf"]},
            "direction": g.get("direction", "dynamic"),
            "execution": "next_candle_open",
            "risk": {
                "account_risk_percent": float(g["risk"]),
                "max_notional_multiple": float(g["cap"]),
                "stop_loss": {"type": "percent", "value": float(g["sl"])},
                "take_profit": {"type": "risk_reward", "value": float(g.get("rr", 3))},
            },
        }
        if kind == "pullback":
            threshold = float(g["threshold"])
            if not 0 <= threshold <= 100:
                raise ValueError("RSI threshold must be between 0 and 100")
            d["indicators"] = [
                {"id": "trend", "type": "EMA", "period": int(g["ema"])},
                {"id": "momentum", "type": "RSI", "period": int(g["rsi"])},
            ]
            d["entry"] = {
                "mode": "all",
                "conditions": [
                    {
                        "left": "close",
                        "operator": "greater_than"
                        if g["side"] == "above"
                        else "less_than",
                        "right": "trend",
                    },
                    {
                        "left": "momentum",
                        "operator": "crosses_" + g["cross"],
                        "right": threshold,
                    },
                ],
            }
        elif kind == "crossover":
            if int(g["fast"]) >= int(g["slow"]):
                raise ValueError(
                    "First EMA period must be less than the second EMA period"
                )
            d["indicators"] = [
                {"id": "fast", "type": "EMA", "period": int(g["fast"])},
                {"id": "slow", "type": "EMA", "period": int(g["slow"])},
            ]
            d["entry"] = {
                "mode": "all",
                "conditions": [
                    {
                        "left": "fast",
                        "operator": "crosses_" + g["cross"],
                        "right": "slow",
                    }
                ],
            }
        else:
            d["schedule"] = {
                "timezone": "UTC",
                "candle_open_time": g["time"],
                "frequency": "daily",
                "max_trades_per_day": 1,
                "signal": "candle_direction",
                "doji": "skip",
            }
            d["risk"].update(
                point_size_source="exchange_tick_size",
                stop_loss={"type": "fixed_points", "value": float(g["sl"])},
                take_profit={"type": "fixed_points", "value": float(g["tp"])},
            )
        return professional_title(Strategy.model_validate(d).model_dump(mode="json"))
    return None


@contextmanager
def db():
    p = Path(
        os.getenv("QUANTCRITIC_MEMORY_DB", str(BASE / ".quantcritic/intelligence.db"))
    ).expanduser()
    p.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(p, timeout=10)
    con.row_factory = sqlite3.Row
    try:
        con.executescript("""CREATE TABLE IF NOT EXISTS examples(id INTEGER PRIMARY KEY, prompt_key TEXT NOT NULL, prompt TEXT NOT NULL, strategy TEXT NOT NULL, revision TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
        CREATE UNIQUE INDEX IF NOT EXISTS one_active ON examples(prompt_key) WHERE active=1;
        CREATE TABLE IF NOT EXISTS counters(name TEXT PRIMARY KEY, value INTEGER NOT NULL DEFAULT 0);""")
        try:
            p.chmod(0o600)
        except OSError:
            pass
        yield con
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()


def _inc(con, name):
    con.execute(
        "INSERT INTO counters(name,value) VALUES (?,1) ON CONFLICT(name) DO UPDATE SET value=value+1",
        (name,),
    )


def _event(name):
    with db() as con:
        _inc(con, name)


def remember(text, strategy, confirmed):
    if confirmed is not True:
        raise ValueError(
            "Explicit user confirmation is required to learn a prompt mapping"
        )
    if preflight(text):
        raise ValueError(
            "Unsupported prompt requirements: " + " ".join(preflight(text))
        )
    assert_consistent(text, strategy)
    payload = _canonical(strategy)
    key = _key(text)
    with db() as con:
        con.execute("BEGIN IMMEDIATE")
        old = con.execute(
            "SELECT * FROM examples WHERE prompt_key=? AND active=1", (key,)
        ).fetchone()
        if old and old["strategy"] == payload and old["revision"] == REVISION:
            return {"id": old["id"], "status": "already_learned"}
        con.execute("UPDATE examples SET active=0 WHERE prompt_key=?", (key,))
        cur = con.execute(
            "INSERT INTO examples(prompt_key,prompt,strategy,revision) VALUES (?,?,?,?)",
            (key, text.strip(), payload, REVISION),
        )
        _inc(con, "corrections_saved" if old else "examples_saved")
        return {
            "id": cur.lastrowid,
            "status": "learned",
            "supersedes": old["id"] if old else None,
        }


def activate(id, confirmed):
    if confirmed is not True:
        raise ValueError("Explicit confirmation required")
    with db() as con:
        con.execute("BEGIN IMMEDIATE")
        r = con.execute("SELECT * FROM examples WHERE id=?", (id,)).fetchone()
        if not r or r["revision"] != REVISION:
            raise ValueError("Unknown or incompatible memory revision")
        if preflight(r["prompt"]):
            raise ValueError("Stored prompt is incompatible with current engine")
        assert_consistent(
            r["prompt"], json.loads(_canonical(json.loads(r["strategy"])))
        )
        con.execute(
            "UPDATE examples SET active=0 WHERE prompt_key=?", (r["prompt_key"],)
        )
        con.execute("UPDATE examples SET active=1 WHERE id=?", (id,))
        _inc(con, "rollbacks")
    return {"id": id, "active": True}


def forget(id, confirmed):
    if confirmed is not True:
        raise ValueError("Explicit confirmation required")
    with db() as con:
        cur = con.execute("DELETE FROM examples WHERE id=?", (id,))
        if cur.rowcount != 1:
            raise ValueError("Unknown memory ID")
    return {"id": id, "deleted": True}


def _draft(strategy, source, notes, **extra):
    return {
        "status": "draft",
        "questions": [],
        "assumptions": notes,
        "strategy": strategy,
        "requires_user_approval": True,
        "intelligence": {"source": source, **extra},
    }


def _clarify(question):
    return {
        "status": "clarification_required",
        "questions": [question],
        "assumptions": [],
        "strategy": None,
        "requires_user_approval": True,
        "intelligence": {"source": "local_unresolved"},
    }


def parse_adaptive(text, provider, mode="hybrid"):
    _event("requests")
    questions = preflight(text)
    if questions:
        _event("local_unresolved")
        return {**_clarify(questions[0]), "questions": questions}
    effective, _ = resolve(text)
    correction_notes = (
        [
            "Explicit correction applied to earlier rules; unchanged clauses retained. Review the final rules."
        ]
        if effective != text
        else []
    )
    if mode != "gemini":
        with db() as con:
            row = con.execute(
                "SELECT * FROM examples WHERE prompt_key=? AND active=1 AND revision=?",
                (_key(text), REVISION),
            ).fetchone()
            if row and row["prompt"] == text.strip():
                try:
                    strategy = json.loads(_canonical(json.loads(row["strategy"])))
                    report = assert_consistent(text, strategy)
                except (ValueError, TypeError):
                    _inc(con, "invalid_memory")
                else:
                    _inc(con, "memory_hits")
                    return {
                        **_draft(
                            professional_title(strategy),
                            "approved_memory",
                            [
                                "Exact previously approved prompt; revalidated against current DSL. Review again."
                            ],
                            memory_id=row["id"],
                        ),
                        "interpretation_report": report,
                    }
        try:
            strategy = local_strategy(effective) or flexible_strategy(effective)
            if strategy is None:
                normalized = normalize_user_language(effective)
                if normalized != effective:
                    strategy = local_strategy(normalized) or flexible_strategy(
                        normalized
                    )
            if strategy is not None:
                report = assert_consistent(text, strategy)
        except (ValueError, ValidationError) as exc:
            if mode == "local":
                _event("local_unresolved")
                return _clarify("Local rule failed validation: " + str(exc)[:500])
            _event("local_rejected")
            strategy = None
        if strategy is not None:
            _event("local_hits")
            return {
                **_draft(
                    strategy,
                    "local_rules",
                    [
                        "Matched complete supported local rules. No external AI request was made. Position sizing for workspace runs is set in Test Strategy."
                    ]
                    + correction_notes,
                ),
                "interpretation_report": report,
            }
        if mode == "local":
            _event("local_unresolved")
            return _clarify(
                "No exact approved example or supported local grammar matched. Use a local template or switch to Hybrid/Gemini mode."
            )
    _event("provider_requests")
    try:
        result = provider(text)
    except RuntimeError:
        _event("provider_errors")
        raise
    result = dict(result)
    if correction_notes:
        result["assumptions"] = list(result.get("assumptions", [])) + correction_notes
    if result.get("strategy") is not None:
        result["strategy"] = professional_title(result["strategy"])
        result["interpretation_report"] = assert_consistent(text, result["strategy"])
    result["intelligence"] = {"source": "gemini", "mode": mode}
    _event(
        "provider_drafts"
        if result.get("status") == "draft"
        else "provider_clarifications"
    )
    return result


class LearnRequest(StrictModel):
    text: str = Field(min_length=5, max_length=8000)
    strategy: Strategy
    confirmed: Literal[True]


class ApprovalRequest(StrictModel):
    strategy: Strategy
    text: str | None = Field(default=None, min_length=5, max_length=8000)
    learn: bool = False
    confirmed: Literal[True]


def approved_context(text):
    """Retrieve related examples only as contextual evidence; never execute by similarity."""

    def tokens(t):
        return set(re.findall(r"[a-z]{3,}", t.lower())) - {
            "the",
            "and",
            "with",
            "for",
            "from",
            "only",
            "strategy",
            "backtest",
            "trade",
            "using",
        }

    q = tokens(text)
    if not q:
        return []
    with db() as con:
        rows = con.execute(
            "SELECT prompt,strategy FROM examples WHERE active=1 AND revision=? ORDER BY id DESC LIMIT 200",
            (REVISION,),
        ).fetchall()
    matches = []
    for row in rows:
        p = tokens(row["prompt"])
        score = len(q & p) / max(1, len(q | p))
        if score >= 0.25 and len(q & p) >= 3:
            try:
                payload = json.loads(_canonical(json.loads(row["strategy"])))
                if preflight(row["prompt"]):
                    continue
                assert_consistent(row["prompt"], payload)
            except (ValueError, TypeError):
                continue
            matches.append(
                (
                    score,
                    {
                        "previous_prompt": row["prompt"][:1800],
                        "approved_dsl": professional_title(payload),
                    },
                )
            )
    return [v for _, v in sorted(matches, key=lambda pair: pair[0], reverse=True)[:2]]


class Confirm(StrictModel):
    confirmed: Literal[True]


def stats():
    with db() as con:
        counters = {
            r["name"]: r["value"] for r in con.execute("SELECT * FROM counters")
        }
        counts = con.execute(
            "SELECT count(*) AS versions,coalesce(sum(CASE WHEN revision=? THEN active ELSE 0 END),0) AS active,coalesce(sum(CASE WHEN revision!=? THEN active ELSE 0 END),0) AS archived FROM examples",
            (REVISION, REVISION),
        ).fetchone()
    local = counters.get("local_hits", 0) + counters.get("memory_hits", 0)
    return {
        "revision": REVISION,
        "active_examples": counts["active"],
        "saved_versions": counts["versions"],
        "archived_incompatible_examples": counts["archived"],
        "local_drafts": local,
        "counters": counters,
        "warning": "Counts are routing events, not accuracy or profitability. No model weights are trained.",
    }


def make_router(guarded):
    router = APIRouter(prefix="/api/intelligence", tags=["Adaptive intelligence"])

    @router.get("/stats")
    def get_stats():
        return guarded(stats)

    @router.get("/templates")
    def templates():
        return {"templates": [LOCAL_EMA, LOCAL_SCHEDULE, LOCAL_CROSSOVER]}

    @router.post("/approve")
    def approve(req: ApprovalRequest):
        def work():
            strategy = req.strategy.model_dump(mode="json")
            if req.learn and not req.text:
                raise ValueError("Learning requires the reviewed prompt")
            report = None
            if req.text:
                if preflight(req.text):
                    raise ValueError(
                        "Unsupported prompt requirements: "
                        + " ".join(preflight(req.text))
                    )
                report = assert_consistent(req.text, strategy)
            learning = remember(req.text, req.strategy, True) if req.learn else None
            return {
                "valid": True,
                "strategy": strategy,
                "learning": learning,
                "interpretation_report": report,
            }

        return guarded(work)

    @router.post("/learn")
    def learn(req: LearnRequest):
        return guarded(lambda: remember(req.text, req.strategy, req.confirmed))

    @router.get("/examples")
    def examples():
        def work():
            with db() as con:
                rows = con.execute(
                    "SELECT id,prompt,strategy,revision,active,created_at FROM examples ORDER BY id DESC LIMIT 100"
                ).fetchall()
                return {
                    "examples": [
                        {
                            **dict(r),
                            "strategy": json.loads(r["strategy"]),
                            "active": bool(r["active"]),
                        }
                        for r in rows
                    ]
                }

        return guarded(work)

    @router.post("/examples/{id}/activate")
    def rollback(id: int, req: Confirm):
        return guarded(lambda: activate(id, req.confirmed))

    @router.post("/examples/{id}/delete")
    def remove(id: int, req: Confirm):
        return guarded(lambda: forget(id, req.confirmed))

    return router
