"""Conservative, deterministic requirement checks. Not a natural-language oracle.
Only explicit, recognized assertions are enforced; every other rule requires human review.
No model-generated claims are treated as evidence.
"""

from __future__ import annotations
import math
import re
from .schemas import Strategy, ConditionGroup
from .language import normalize_user_language
from .corrections import resolve
from .schedule_days import DAYS, requested_days

N = r"(\d+(?:\.\d+)?)"
FLAGS = re.I


def _text(text):
    text, _ = resolve(text)
    return re.sub(
        r"(?<=\d),(?=\d{3}\b)",
        "",
        normalize_user_language(text)
        .lower()
        .replace("**", "")
        .replace("`", "")
        .replace("–", "-")
        .replace("−", "-"),
    )


def _matches(pattern, text):
    return list(re.finditer(pattern, text, FLAGS))


def _close(a, b):
    return isinstance(a, (float, int)) and math.isclose(
        a, b, rel_tol=1e-9, abs_tol=1e-9
    )


def preflight(text):
    """Only clear conflicts / unsupported requests, not speculative intent."""
    _, edit_errors = resolve(text)
    if edit_errors:
        return edit_errors
    t = _text(text)
    questions = []
    # Explicit simple conflicts and impossible inputs, before the provider is called.
    repeated = re.search(
        r"\b(?:stop loss|sl)\s*"
        + N
        + r"%\s*(?:rakho\s+)?(?:aur|and)\s+(?:same trade ka|for the same trade|the same trade(?: has)?)\s+(?:fixed )?(?:stop loss|sl)\s*"
        + N
        + r"%",
        t,
    )
    if repeated and float(repeated[1]) != float(repeated[2]):
        questions.append(
            f"Conflicting stop loss percentages: {repeated[1]}% and {repeated[2]}%. Which single percentage should apply?"
        )
    if re.search(
        r"\bfuture candles? ki information entry decide karne ke liye use karo\b|\buse (?:information from )?future candles? (?:to decide|to determine|for) (?:the )?entr(?:y|ies)\b",
        t,
    ):
        if not re.search(
            r"\b(?:do not|don't|never) use (?:information from )?future candles?", t
        ):
            questions.append(
                "Future candle information is unavailable at entry time. Choose a signal based on already confirmed candles; look-ahead entries are unsupported."
            )
    if re.search(
        r"\bhistorical ohlc candles? se exact order book activity reconstruct karo\b|\breconstruct exact order book activity from historical ohlc",
        t,
    ):
        if not re.search(r"\b(?:do not|don't|never) reconstruct", t):
            questions.append(
                "Historical OHLC cannot reconstruct exact order book activity, iceberg or individual whale orders. Provide an OHLC-based rule or use a different data/engine capability."
            )
    restrictions = requested_days(t)
    if len(set(restrictions)) > 1:
        questions.append(
            "Conflicting UTC entry-day restrictions. Specify one allowed weekday list."
        )
    if restrictions and not restrictions[0]:
        questions.append(
            "The entry-day restriction excludes every day. Select at least one UTC entry day."
        )
    if not restrictions and re.search(
        r"\b(?:only (?:trade |enter )?on|trade only(?: on)?|never trade on|do not trade on|dont trade on|don't trade on|skip trading on|skip)\s+(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday|weekend|week ?day)s?\b",
        t,
    ):
        questions.append(
            "Specify the UTC entry weekdays explicitly, for example: Trade only on weekdays (UTC)."
        )
    unsupported = [
        (
            r"\b(?:use|apply|enable)\s+(?:a\s+)?martingale\b",
            "Martingale position sizing is not supported. The original rule cannot be executed.",
        ),
        (
            r"\b(?:allow|open|hold)\s+(?:[2-9]|[1-9]\d+|two|three|multiple)\s+(?:simultaneous\s+)?(?:open\s+)?positions\b",
            "Concurrent positions are not supported; the engine allows one open position.",
        ),
        (
            r"\b(?:use|allow|with)\s+(?:[2-9]|[1-9]\d+)(?:\.\d+)?\s*x\s+leverage\b",
            "Leverage above 1x is not supported.",
        ),
        (
            r"\b(?:use|require|enable|apply)\s+(?:tick-by-tick|intrabar)\s+trailing\s+(?:stop|sl)\b",
            "Trailing stops update on confirmed candle closes, not intrabar ticks.",
        ),
        (
            r"\b(?:include|model|charge)\s+(?:actual\s+)?funding\s+(?:fees|payments|rates|charges)\b",
            "Funding payments are not modeled by the current execution engine.",
        ),
    ]
    unsupported += [
        (
            r"\b(?:breakeven|break even)\b[^.;\n]{0,60}\b(?:immediately|same candle|intrabar|tick-by-tick)\b",
            "Breakeven can be triggered by a price touch or a close, but the new stop is active from the next execution candle. Immediate intrabar activation is unsupported.",
        )
    ]
    unsupported += [
        (
            r"\b(?:use|enable|allow|apply)\s+(?:a\s+)?(?:pyramiding|dca|grid trading)\b",
            "Pyramiding, DCA and grid execution are not supported by the one-position engine.",
        ),
        (
            r"\b(?:enter|buy|sell)\s+(?:at|on)\s+(?:the\s+)?(?:same|signal) candle close\b",
            "Entry is modeled at the next candle open, not the signal close.",
        ),
        (
            r"\b(?:close|exit)\s+(?:all positions|the position|the trade)\s+at session end\b",
            "A trading window gates entries only; automatic session-end exit is not supported.",
        ),
    ]
    for p, q in unsupported:
        if any(
            not re.search(
                r"(?:do not|don't|never|without|not to)\s*$",
                t[max(0, m.start() - 20) : m.start()],
            )
            for m in _matches(p, t)
        ):
            questions.append(q)
    # Detect contradictory repeated standalone risk clauses (not illustrative prose).
    for label, pattern in [
        ("account risk", r"account risk(?: percentage)?\s*:?\s*" + N + r"%"),
        ("stop loss", r"(?:initial )?(?:stop loss|sl)\s*:?\s*" + N + r"%"),
        ("target R", r"(?:take profit|tp|target)\s*:?\s*" + N + r"\s*r"),
    ]:
        vals = {
            float(m[1])
            for c in re.split(r"(?<!\d)\.|\.(?!\d)|[;\n]+", t)
            if (m := re.fullmatch(pattern, c.strip(), FLAGS))
        }
        if len(vals) > 1:
            questions.append(
                f"Conflicting {label} values: {', '.join(map(str, sorted(vals)))}. Which single value should be used?"
            )
    if re.search(
        r"\b(?:stop[- ]loss|sl|take[- ]profit|tp|target)\s*:?\s*" + N + r"\s*pips\b", t
    ) and not re.search(r"\b(?:pip[_ ]size|(?:one|1) pip (?:equals|is|=))\b", t):
        questions.append(
            "What price movement does one pip represent for this crypto symbol? Crypto has no universal pip size."
        )
    if _matches(
        r"\b(?:no fixed (?:take profit|target)|no take profit)\b", t
    ) and _matches(
        r"\b(?:take profit|tp|target)\s*:?\s*"
        + N
        + r"\s*(?:r\b|%|ticks\b|pips\b|usdt\b)",
        t,
    ):
        questions.append(
            "The request contains both no fixed target and a numeric final target. Which exit rule should apply?"
        )
    signal = re.search(
        r"\b(?:at exactly |daily utc candle at )?(\d{1,2}:\d{2})\s*utc\s*candle\b|\b(?:daily utc candle at|candle opens at)\s*(\d{1,2}:\d{2})",
        t,
    )
    gate = re.search(
        r"\b(?:never|do not|don\'t)\s+enter before (?:the )?(\d{1,2}:\d{2})\s*utc candle closes",
        t,
    )
    if signal and gate and (signal[1] or signal[2]) != gate[1]:
        questions.append(
            "Conflicting UTC signal and earliest entry candle. Should entry occur immediately after the scheduled candle closes, or after the later restriction? Please provide one consistent rule."
        )
    return questions


def audit(text, strategy):
    _, edit_errors = resolve(text)
    if edit_errors:
        raise RequirementMismatch(" ".join(edit_errors))
    s = Strategy.model_validate(strategy)
    t = _text(text)
    checks = []

    def add(field, expected, actual, ok):
        checks.append(
            {
                "field": field,
                "requested": str(expected),
                "generated": str(actual),
                "status": "matched" if ok else "mismatch",
            }
        )

    def num(field, expected, actual):
        add(field, expected, actual, _close(actual, expected))

    def exact(field, expected, actual):
        add(field, expected, actual, expected == actual)

    def values(pattern, field, actual):
        for m in _matches(pattern, t):
            num(field, float(m[1]), actual)

    # Explicit symbol tokens: only assert when one unique symbol is present.
    symbols = set(re.findall(r"\b[a-z0-9]{1,24}usdt\b", t))
    if len(symbols) == 1:
        exact("Market symbol", next(iter(symbols)).upper(), s.market.symbol)
    # Only assert a single distinct timeframe, never mistake HTF bias for execution.
    frames = set()
    for m in _matches(r"\b(1m|5m|15m|30m|1h|4h|1d)\b", t):
        frames.add(m[1].lower())
    for m in _matches(r"\b(\d+)\s*[- ]?\s*(minute|hour|day)s?\b", t):
        v = m[1] + {"minute": "m", "hour": "h", "day": "d"}[m[2].lower()]
        if v in ("1m", "5m", "15m", "30m", "1h", "4h", "1d"):
            frames.add(v)
    if len(frames) == 1 and not re.search(
        r"\binvalidate\s+(?:bullish|bearish)\s+order blocks?\s+when\b", t
    ):
        exact("Execution timeframe", next(iter(frames)), s.market.timeframe)
    for m in _matches(
        r"\binvalidate\s+(bullish|bearish)\s+order blocks?\s+when\s+(?:a\s+)?(?:confirmed\s+)?(1h|4h|15m|30m|5m|1m|1d|1[- ]?hour|4[- ]?hour|15[- ]?minute|30[- ]?minute)\s+candle\s+closes\s+(below|above)",
        t,
    ):
        side = "long" if m[1] == "bullish" else "short"
        inv = getattr(s.setups, side).invalidation if s.setups else s.invalidation
        tf = (
            m[2]
            .replace("-", "")
            .replace(" ", "")
            .replace("hour", "h")
            .replace("minute", "m")
        )
        exact(
            side + " invalidation timeframe",
            tf,
            (inv.timeframe or s.market.timeframe) if inv else None,
        )
        exact(
            side + " invalidation condition",
            "close_" + m[3],
            inv.condition if inv else None,
        )
    for side in ("long", "short"):
        if _matches(r"\b" + side + r"\s+only\b|\bonly\s+" + side + r"\b", t):
            exact("Direction", side, s.direction)
    if _matches(
        r"\b(?:both long and short|both directions|long and short entries)\b", t
    ):
        add(
            "Two-sided direction",
            "both or scheduled dynamic",
            s.direction,
            s.direction in ("both", "dynamic"),
        )
    if _matches(r"\bno leverage\b|\bleverage (?:nahi|nhi)\b", t):
        add(
            "No leverage",
            "at most 1x",
            s.risk.max_notional_multiple,
            s.risk.max_notional_multiple is not None
            and s.risk.max_notional_multiple <= 1,
        )
    values(
        r"\b(?:max(?:imum)? (?:notional )?exposure|maximum notional multiple)\s*:?\s*"
        + N
        + r"\s*x\b",
        "Maximum exposure",
        s.risk.max_notional_multiple,
    )
    values(
        r"\baccount risk(?: percentage)?\s*:?\s*" + N + r"\s*%",
        "Account risk (%)",
        s.risk.account_risk_percent,
    )
    values(
        r"\baccount (?:ka )?" + N + r"\s*%\s*risk\b",
        "Account risk (%)",
        s.risk.account_risk_percent,
    )
    values(
        r"\brisk\s*" + N + r"\s*%\s*of (?:current )?account equity\b",
        "Account risk (%)",
        s.risk.account_risk_percent,
    )
    sl = s.risk.stop_loss
    tp = s.risk.take_profit
    mg = s.risk.exit_management
    for m in _matches(
        r"\b(?:account risk|risk budget|risk per trade)\s*:?\s*(?:\$\s*"
        + N
        + r"|"
        + N
        + r"\s*usdt)\b",
        t,
    ):
        num("Cash risk budget (USDT)", float(m[1] or m[2]), s.risk.account_risk_usdt)
    for label, pattern, rule in [
        ("SL", r"(?:stop[- ]loss|sl)", sl),
        ("TP", r"(?:take[- ]profit|tp|target)", tp),
    ]:
        for m in _matches(
            r"\b"
            + pattern
            + r"\s*:?\s*"
            + N
            + r"\s*(?:usdt price points|usdt price distance|usdt price movement)\b",
            t,
        ):
            actual = (
                rule.value
                if rule.type == "price_distance"
                else rule.value * s.risk.point_size
                if rule.type == "fixed_points" and s.risk.point_size_source == "manual"
                else None
            )
            num(label + " price distance", float(m[1]), actual)
        for m in _matches(r"\b" + pattern + r"\s*:?\s*" + N + r"\s*pips\b", t):
            exact(label + " unit", "fixed_pips", rule.type)
            num(label + " pips", float(m[1]), rule.value)
    for m in _matches(
        r"\b(?:wick fraction|wick at least|wick minimum|minimum wick)\s*:?\s*"
        + N
        + r"\s*%",
        t,
    ):
        actual = [
            x.wick_fraction * 100
            for x in s.all_steps()
            if x.event == "rejection" or x.confirmation == "wick_rejection"
        ]
        add(
            "Wick rejection (%)",
            float(m[1]),
            actual,
            bool(actual) and all(_close(x, float(m[1])) for x in actual),
        )
    if _matches(
        r"\b(?:stop loss|sl)\s*:?\s*(?:at |below |above |on )?(?:the )?signal candle(?:[ -](?:high|low))?",
        t,
    ):
        exact("Stop reference", "signal_candle", sl.type)
    for m in _matches(
        r"\b(?:stop loss|sl)\s*:?\s*"
        + N
        + r"\s*(?:usdt|price points?)\s*(?:below|above)\s+(?:the )?signal candle(?:[ -](?:high|low))?",
        t,
    ):
        exact("Stop reference", "signal_candle", sl.type)
        num(
            "Signal candle absolute buffer",
            float(m[1]),
            sl.buffer_price_distance if sl.type == "signal_candle" else None,
        )
    # Directional signal-candle rules can be in a heading followed by LONG/SHORT clauses.
    for m in _matches(
        r"\b(long|short|buy|sell)\s*:\s*"
        + N
        + r"\s*(usdt|price points?|%)\s*(below|above)\s+(?:the )?signal candle(?:'s|’s)?[ -](high|low)\b",
        t,
    ):
        direction = "long" if m[1] in ("long", "buy") else "short"
        exact("Stop reference", "signal_candle", sl.type)
        exact(
            direction + " signal stop direction",
            ("below", "low") if direction == "long" else ("above", "high"),
            (m[4], m[5]),
        )
        num(
            "Signal candle buffer",
            float(m[2]),
            (sl.buffer_percent if m[3] == "%" else sl.buffer_price_distance)
            if sl.type == "signal_candle"
            else None,
        )
        if sl.type == "signal_candle":
            num(
                "Unused stop buffer",
                0,
                sl.buffer_price_distance if m[3] == "%" else sl.buffer_percent,
            )
    for m in _matches(
        r"\b(?:stop[- ]loss|sl)\s*:?\s*"
        + N
        + r"\s*(usdt|price points?|%)\s*(below|above)\s+(?:the )?signal candle(?:'s|’s)?[ -](high|low)\b",
        t,
    ):
        exact("Stop reference", "signal_candle", sl.type)
        num(
            "Signal candle buffer",
            float(m[1]),
            (sl.buffer_percent if m[2] == "%" else sl.buffer_price_distance)
            if sl.type == "signal_candle"
            else None,
        )
        if s.direction in ("long", "short"):
            exact(
                "Signal stop direction",
                ("below", "low") if s.direction == "long" else ("above", "high"),
                (m[3], m[4]),
            )
    for m in _matches(r"\b1\s*:\s*" + N + r"\s*(?:r\s*)?ke?\s+baad\s+breakeven\b", t):
        num(
            "Breakeven trigger (R)",
            float(m[1]),
            mg.breakeven.trigger_r if mg and mg.breakeven else None,
        )
        exact(
            "Breakeven trigger mode",
            "touch",
            mg.breakeven.trigger_mode if mg and mg.breakeven else None,
        )
    # Require percent directly following SL, and ignore reference/buffer/conditional stops.
    for m in _matches(
        r"\b(?:initial )?(?:stop[- ]loss|sl)\s*:?\s*" + N + r"\s*%(?!\w)([^.;\n,]*)", t
    ):
        tail = m[2].strip()
        if re.match(r"(?:below|above)\s+(?!entry\b)|(?:buffer|of atr|trailing)", tail):
            continue
        if re.search(
            r"\b(?:trailing|breakeven)\s*$", t[max(0, m.start() - 18) : m.start()]
        ):
            continue
        add("Initial SL type", "percent", sl.type, sl.type == "percent")
        num("Initial SL (%)", float(m[1]), sl.value if sl.type == "percent" else None)
    for m in _matches(r"\b(?:stop[- ]loss|sl)\s*:?\s*" + N + r"\s*ticks\b", t):
        exact("Initial SL type", "fixed_points", sl.type)
        num("Initial SL (ticks)", float(m[1]), sl.value)
        exact("Point source", "exchange_tick_size", s.risk.point_size_source)
    for m in _matches(
        r"\b(?:take[- ]profit|tp|(?:final )?target)\s*:?\s*"
        + N
        + r"\s*r\b|\b(?:risk[- ]to[- ]reward(?: ratio)?|risk reward|rr)\s*(?:of )?:?\s*1\s*:\s*"
        + N,
        t,
    ):
        expected = float(m[1] or m[2])
        actual = (
            tp.value
            if tp.type == "risk_reward"
            else tp.value / sl.value
            if (
                tp.type == sl.type
                and sl.type
                in ("percent", "fixed_points", "price_distance", "fixed_pips")
            )
            else None
        )
        num("Final reward / risk (R)", expected, actual)
    for m in _matches(
        r"\b(?:take[- ]profit|tp|(?:final )?target)\s*:?\s*" + N + r"\s*%", t
    ):
        actual = (
            tp.value
            if tp.type == "percent"
            else sl.value * tp.value
            if tp.type == "risk_reward" and sl.type == "percent"
            else None
        )
        num("Final TP (%)", float(m[1]), actual)
    for m in _matches(
        r"\b(?:take[- ]profit|tp|(?:final )?target)\s*:?\s*" + N + r"\s*ticks\b", t
    ):
        actual = (
            tp.value
            if tp.type == "fixed_points"
            else sl.value * tp.value
            if tp.type == "risk_reward" and sl.type == "fixed_points"
            else None
        )
        num("Final TP (ticks)", float(m[1]), actual)
    if _matches(
        r"\b(?:next candle(?:\'s)? open|next candle opening|next candle at open)\b", t
    ):
        exact("Execution", "next_candle_open", s.execution)
    for m in _matches(
        r"\b(?:daily utc candle at|candle opening at(?: exactly)?|candle opens at)\s*(\d{1,2}):(\d{2})\s*(am|pm)?\s*(?:utc)?",
        t,
    ):
        hour = int(m[1])
        minute = int(m[2])
        mer = m[3]
        if mer and 1 <= hour <= 12:
            hour = hour % 12 + (12 if mer == "pm" else 0)
        if hour < 24 and minute < 60:
            exact(
                "Scheduled candle (UTC)",
                f"{hour:02}:{minute:02}",
                s.schedule.candle_open_time if s.schedule else None,
            )
    days = requested_days(t)
    if days:
        actual = tuple(s.effective_weekdays() or DAYS)
        for required in days:
            exact("Allowed UTC entry weekdays", required, actual)
    elif s.effective_weekdays() is not None:
        exact(
            "Unrequested weekday restriction",
            tuple(DAYS),
            tuple(s.effective_weekdays()),
        )
    if _matches(
        r"\b(?:one trade per utc day|maximum one trade per utc (?:calendar )?day)\b", t
    ):
        exact("Daily trade limit", 1, s.effective_daily_limit())
    elif not s.schedule and s.max_trades_per_day is not None:
        exact("Unrequested daily trade limit", None, s.max_trades_per_day)
    if _matches(
        r"\b(?:one point equals one binance (?:exchange )?price tick|exchange_tick_size|one point (?:is|=) one (?:binance )?(?:exchange )?(?:price )?tick)\b",
        t,
    ):
        exact("Point source", "exchange_tick_size", s.risk.point_size_source)
        for m in _matches(r"\b(?:stop[- ]loss|sl)\s*:?\s*" + N + r"\s*points\b", t):
            exact("Initial SL type", "fixed_points", sl.type)
            num("Initial SL (points)", float(m[1]), sl.value)
        for m in _matches(
            r"\b(?:take[- ]profit|tp|target)\s*:?\s*" + N + r"\s*points\b", t
        ):
            actual = (
                tp.value
                if tp.type == "fixed_points"
                else sl.value * tp.value
                if tp.type == "risk_reward" and sl.type == "fixed_points"
                else None
            )
            num("Final TP (points)", float(m[1]), actual)
    if _matches(r"\b(?:no indicators|without any indicators|without indicators)\b", t):
        add("No indicators", "none", [i.type for i in s.indicators], not s.indicators)
    for m in _matches(r"\b(ema|sma|rsi|adx)\s*\(?\s*(\d{1,3})\s*\)?", t):
        typ = m[1].upper()
        period = int(m[2])
        if typ == "RSI" and re.search(
            r"stochastic\s*$", t[max(0, m.start() - 20) : m.start()]
        ):
            continue
        actual = [i.period for i in s.indicators if i.type == typ]
        add(typ + " period", period, actual, period in actual)

    # Check required atomic conditions for recognized one-sided, conjunctive clauses.
    # Never claim proof of equivalence for arbitrary nested logic.
    def mandatory(group):
        if group is None or (
            group.mode != "all"
            and not (group.mode == "any" and len(group.conditions) == 1)
        ):
            return []
        return [
            x
            for c in group.conditions
            for x in (mandatory(c) if isinstance(c, ConditionGroup) else [c])
        ]

    # Recognized side-specific trend gate: opposite conditions must not be a shared OR.
    trend_patterns = [
        r"price ema\s*\(?([0-9]+)\)?\s+ke upar ho toh sirf buy[^.;\n]*?neeche ho toh sirf sell",
        r"price (?:is )?above (?:the )?(?:last confirmed )?(?:(?:1h|1[- ]?hour|daily|4h) )?ema\s*\(?([0-9]+)\)?[^.;\n]{0,55}?(?:only (?:buy|long)|(?:buy|long) only)[^.;\n]{0,65}?(?:below|under)[^.;\n]{0,65}?(?:only (?:sell|short)|(?:sell|short) only)",
        r"(?:buy|long) only (?:when|if) price (?:is )?above (?:the )?(?:last confirmed )?(?:(?:1h|1[- ]?hour|daily|4h) )?ema\s*\(?([0-9]+)\)?[ .;,\n]+(?:sell|short) only (?:when|if) price (?:is )?below",
    ]
    for m in [m for p in trend_patterns for m in _matches(p, t)]:
        period = int(m[1])
        ema_ids = {i.id for i in s.indicators if i.type == "EMA" and i.period == period}
        if re.search(
            r"\b(?:1 hour|1h|1-hour)\b[^.;\n]{0,55}\bema\s*\(?" + str(period) + r"\)?",
            t,
        ):
            ema_ids = {
                i.id
                for i in s.indicators
                if i.id in ema_ids and (i.timeframe or s.market.timeframe) == "1h"
            }
        for side, op in [("long", "greater_than"), ("short", "less_than")]:
            group = getattr(s.entries, side) if s.entries else None
            ok = any(
                c.operator == op
                and c.right in ema_ids
                and (
                    c.left == "close"
                    or any(
                        i.id == c.right and c.left == "close_" + str(i.timeframe)
                        for i in s.indicators
                    )
                )
                for c in mandatory(group)
            )
            add(
                side + " mandatory EMA direction gate",
                f"close {op} EMA {period}",
                group.model_dump() if group else None,
                ok,
            )
    # Match an explicit mirrored sweep setup, not an arbitrary countertrend use of sweeps.
    mirrored = bool(
        _matches(
            r"\b(?:sell ke liye exact opposite rules|sell ke liye opposite rules|short(?: side)? (?:uses?|follows?) (?:the )?(?:exact )?opposite|(?:sell|short) (?:uses? )?(?:the )?(?:exact )?opposite rules|buy-side liquidity sweep)\b",
            t,
        )
    )
    long_sweep = bool(
        _matches(
            r"\b(?:buy|long)(?: ke liye| setup| rules|:)?[^.;\n]{0,100}sell-side liquidity sweep\b",
            t,
        )
    )
    if s.setups and long_sweep and mirrored:
        for side, direction in [("long", "bullish"), ("short", "bearish")]:
            sweeps = [
                e.direction
                for e in getattr(s.setups, side).sequence
                if e.event == "liquidity_sweep"
            ]
            add(
                side + " sweep direction",
                direction,
                sweeps,
                bool(sweeps) and all(x == direction for x in sweeps),
            )
    # An absolute reference buffer is not an entry-relative fixed stop.
    offsets = _matches(
        r"\b(?:swept|sweep) low (?:ke )?"
        + N
        + r"\s*usdt (?:price )?points? (?:neeche|below)[^.;\n]{0,80}?(?:swept|sweep) high (?:ke )?"
        + N
        + r"\s*usdt (?:price )?points? (?:upar|above)",
        t,
    )
    offsets += _matches(
        r"\b"
        + N
        + r"\s*usdt (?:price )?points? below (?:the )?(?:swept|sweep) low[^.;\n]{0,90}?"
        + N
        + r"\s*usdt (?:price )?points? above (?:the )?(?:swept|sweep) high",
        t,
    )
    for m in offsets:
        exact("Swept-level stop type", "reference_level", sl.type)
        num(
            "Swept-low absolute price buffer",
            float(m[1]),
            sl.buffer_price_distance if sl.type == "reference_level" else None,
        )
        num(
            "Swept-high absolute price buffer",
            float(m[2]),
            sl.buffer_price_distance if sl.type == "reference_level" else None,
        )
        for side, field, ref in [
            ("long", "low", sl.reference),
            ("short", "high", sl.short_reference or sl.reference),
        ]:
            events = getattr(s.setups, side).sequence if s.setups else []
            expected = {
                f"${e.id}.{field}" for e in events if e.event == "liquidity_sweep"
            }
            add(
                side + " protective sweep reference",
                sorted(expected),
                ref,
                bool(expected) and ref in expected,
            )

    def ids(typ, period):
        return {
            i.id
            for i in s.indicators
            if i.type == typ
            and i.period == period
            and i.timeframe in (None, s.market.timeframe)
        }

    def clause_check(label, left, operator, right, group=None):
        cs = mandatory(group if group is not None else s.entry) + mandatory(s.bias)

        def present(l, op, r):
            return any(
                c.left in l
                and c.operator == op
                and (
                    c.right in r
                    if isinstance(c.right, str)
                    else any(
                        _close(c.right, v) for v in r if isinstance(v, (float, int))
                    )
                )
                for c in cs
            )

        found = present(left, operator, right)
        if not found and operator in ("crosses_above", "crosses_below"):
            up = operator == "crosses_above"
            # Accept the exact two-bar equivalent, including previous equality.
            # Evaluate the same operand pair across both bars, not unrelated matches.
            for l in left:
                for r in right:
                    if present(
                        {l}, "greater_than" if up else "less_than", {r}
                    ) and present(
                        {l + "[1]"},
                        "less_or_equal" if up else "greater_or_equal",
                        {r + "[1]" if isinstance(r, str) else r},
                    ):
                        found = True
        add(
            label,
            "required condition",
            "present" if found else "not found in mandatory entry conditions",
            found,
        )

    if (
        s.direction in ("long", "short")
        and not s.sequence
        and not re.search(r"\bor\b", t)
    ):
        for m in _matches(
            r"\b(?:candle )?close(?:s)? (above|below) ema\s*\(?([0-9]+)\)?", t
        ):
            clause_check(
                "Close " + m[1] + " EMA " + m[2],
                {"close"},
                "greater_than" if m[1] == "above" else "less_than",
                ids("EMA", int(m[2])),
            )
        for m in _matches(r"\brsi\s*\(?([0-9]+)\)? crosses (above|below) " + N, t):
            clause_check(
                "RSI " + m[1] + " crosses " + m[2] + " " + m[3],
                ids("RSI", int(m[1])),
                "crosses_" + m[2],
                {float(m[3])},
            )
        for m in _matches(
            r"\bema\s*\(?([0-9]+)\)? crosses (above|below) ema\s*\(?([0-9]+)\)?", t
        ):
            clause_check(
                "EMA " + m[1] + " crosses " + m[2] + " EMA " + m[3],
                ids("EMA", int(m[1])),
                "crosses_" + m[2],
                ids("EMA", int(m[3])),
            )
    # Recognized explicitly side-labelled crossover clauses (including previous equality).
    # Do not infer all arbitrary Boolean relationships from natural language.
    if not re.search(r"\bor\b", t):
        for m in _matches(
            r"\b(buy|sell(?: short)?|long|short)\s+when\b[^.;\n]{0,160}?\bema\s*\(?([0-9]+)\)?\s+crosses\s+(above|below)\s+ema\s*\(?([0-9]+)\)?",
            t,
        ):
            side = "long" if m[1] in ("buy", "long") else "short"
            group = (
                getattr(s.entries, side)
                if s.entries
                else s.entry
                if s.direction == side
                else None
            )
            if group is None:
                add(side + " crossover", "explicit directional entry", "missing", False)
            else:
                clause_check(
                    side + " EMA crossover",
                    ids("EMA", int(m[2])),
                    "crosses_" + m[3],
                    ids("EMA", int(m[4])),
                    group,
                )
    for m in _matches(
        r"(?m)^\s*(long|short) entry\s*\n\s*[-*]?\s*ema\s*\(?([0-9]+)\)?\s+crosses\s+(above|below)\s+ema\s*\(?([0-9]+)\)?",
        t,
    ):
        side = m[1]
        group = (
            getattr(s.entries, side)
            if s.entries
            else s.entry
            if s.direction == side
            else None
        )
        if group is None:
            add(side + " crossover", "explicit directional entry", "missing", False)
        else:
            clause_check(
                side + " EMA crossover",
                ids("EMA", int(m[2])),
                "crosses_" + m[3],
                ids("EMA", int(m[4])),
                group,
            )
    for m in _matches(r"\bbollinger bands?\s*\(\s*(\d+)\s*,\s*" + N + r"\s*\)", t):
        expected = (int(m[1]), float(m[2]))
        actual = [
            (i.period, i.stddev) for i in s.indicators if i.type == "BOLLINGER_BANDS"
        ]
        add("Bollinger parameters", expected, actual, expected in actual)
    for pattern, typ in [
        (r"\bbollinger bands?\b", "BOLLINGER_BANDS"),
        (r"\bsupertrend\b", "SUPERTREND"),
        (r"\bvwap\b", "VWAP"),
        (r"\bdonchian(?: channel)?\b", "DONCHIAN"),
        (r"\bstochastic rsi\b", "STOCH_RSI"),
    ]:
        if _matches(pattern, t) and not _matches(
            r"\b(?:no|without|exclude)\s+" + pattern, t
        ):
            add(
                "Indicator",
                typ,
                [i.type for i in s.indicators],
                any(i.type == typ for i in s.indicators),
            )
    for m in _matches(
        r"\b(?:after|at|when price touches)\s+(?:1\s*:\s*)?"
        + N
        + r"\s*r\b[^.;\n]{0,45}\b(?:breakeven|break even|move (?:the )?stop(?: loss)? to (?:the )?entry(?: price)?)\b",
        t,
    ):
        num(
            "Breakeven trigger (R)",
            float(m[1]),
            mg.breakeven.trigger_r if mg and mg.breakeven else None,
        )
        if "touches" in m[0] or re.search(r"1\s*:", m[0]):
            exact(
                "Breakeven trigger mode",
                "touch",
                mg.breakeven.trigger_mode if mg and mg.breakeven else None,
            )
    for m in _matches(
        r"\b(?:breakeven|break even|move stop to entry)\s+at\s+" + N + r"\s*r\b", t
    ):
        num(
            "Breakeven trigger (R)",
            float(m[1]),
            mg.breakeven.trigger_r if mg and mg.breakeven else None,
        )
    for m in _matches(
        r"\b(?:book|exit|close|take)\s+"
        + N
        + r"\s*%\s+(?:of (?:the )?original position\s+)?(?:profit\s+)?at\s+"
        + N
        + r"\s*r\b",
        t,
    ):
        actual = (
            [(p.quantity_percent, p.at_r) for p in mg.partial_targets] if mg else []
        )
        expected = (float(m[1]), float(m[2]))
        add(
            "Partial exit (% at R)",
            expected,
            actual,
            any(_close(q, expected[0]) and _close(r, expected[1]) for q, r in actual),
        )
    lock_patterns = [
        r"profit lock at "
        + N
        + r"\s*r:\s*move stop to \+?"
        + N
        + r"\s*r on (touch|close)",
        r"when (?:the )?price touches "
        + N
        + r"\s*r(?:\s*\([^)]*\))?,?\s*move (?:the )?stop(?: loss)? to (?:positive |\+)?"
        + N
        + r"\s*r",
        r"(?:after|at)\s*(?:1\s*:\s*)?"
        + N
        + r"\s*r\s+(?:move|trail) (?:the )?(?:stop(?: loss)?|sl) to (?:positive |\+)?"
        + N
        + r"\s*r",
        r"(?:1\s*:\s*)?"
        + N
        + r"\s*r hone (?:k|ke) baad sl trail hoke "
        + N
        + r"\s*r pe (?:lg|lag) jaye",
    ]
    requested_locks = set()
    for pattern in lock_patterns:
        for m in _matches(pattern, t):
            trigger, locked = float(m[1]), float(m[2])
            mode = m[3] if m.lastindex == 3 else "touch"
            requested_locks.add((trigger, locked, mode))
            item = next(
                (
                    x
                    for x in (mg.stop_locks if mg else [])
                    if _close(x.trigger_r, trigger) and _close(x.lock_r, locked)
                ),
                None,
            )
            add(
                "Profit lock",
                f"{trigger}R → +{locked}R ({mode})",
                item.model_dump() if item else None,
                bool(item and item.trigger_mode == mode),
            )
    if (
        re.search(r"\b(?:positive|\+)\s*" + N + r"\s*r\b", t)
        and re.search(r"\b(?:move|trail|lock)\b", t)
        and re.search(r"\b(?:stop(?: loss)?|sl)\b", t)
    ):
        for m in _matches(r"(?:positive|\+)\s*" + N + r"\s*r\b", t):
            locked = float(m[1])
            add(
                "Positive stop-lock level",
                locked,
                [x.lock_r for x in mg.stop_locks] if mg else [],
                bool(mg and any(_close(x.lock_r, locked) for x in mg.stop_locks)),
            )
    for m in _matches(
        r"trail stop by "
        + N
        + r"\s*r after "
        + N
        + r"\s*r (touch|close) using (favorable extreme|close)",
        t,
    ):
        tr = mg.trailing_stop if mg else None
        add(
            "Continuous R trailing",
            m[0],
            tr.model_dump() if tr else None,
            bool(
                tr
                and tr.type == "risk_multiple"
                and _close(tr.value, float(m[1]))
                and _close(tr.activation_r, float(m[2]))
                and tr.activation_mode == m[3]
                and tr.basis == m[4].replace(" ", "_")
            ),
        )
    if re.search(
        r"one-time (?:stop-loss|stop loss|stop) adjustment, not a continuously trailing stop",
        t,
    ):
        exact("No continuous trailing", False, bool(mg and mg.trailing_stop))
        if requested_locks:
            add(
                "Only requested stop locks",
                sorted(requested_locks),
                [(x.trigger_r, x.lock_r, x.trigger_mode) for x in mg.stop_locks]
                if mg
                else [],
                bool(
                    mg
                    and {(x.trigger_r, x.lock_r, x.trigger_mode) for x in mg.stop_locks}
                    == requested_locks
                    and not mg.breakeven
                ),
            )
    for m in _matches(r"\b" + N + r"\s*%\s+trailing (?:stop(?: loss)?|sl)\b", t):
        num(
            "Trailing distance (%)",
            float(m[1]),
            mg.trailing_stop.value
            if mg and mg.trailing_stop and mg.trailing_stop.type == "percent"
            else None,
        )
    # Explicit touch/close activation is a material distinction. Keep the old default
    # for prompts that do not specify a mode, and never infer intrabar ordering.
    for m in _matches(
        r"\b(?:breakeven|break even|move stop to entry)\b[^.;\n]{0,65}?\b(?:after|when|once|on)\s+(?:price\s+)?"
        + N
        + r"\s*r\s+(?:is\s+)?(?:reached|hit|touched)\b",
        t,
    ):
        num(
            "Breakeven trigger (R)",
            float(m[1]),
            mg.breakeven.trigger_r if mg and mg.breakeven else None,
        )
        exact(
            "Breakeven trigger mode",
            "touch",
            mg.breakeven.trigger_mode if mg and mg.breakeven else None,
        )
    for m in _matches(
        r"\b(?:breakeven|break even|move stop to entry)\b[^.;\n]{0,65}?\b(?:when|after|once)\s+(?:a\s+)?(?:candle|price)\s+closes?\s+(?:at|beyond|above|below)\s+"
        + N
        + r"\s*r\b",
        t,
    ):
        num(
            "Breakeven trigger (R)",
            float(m[1]),
            mg.breakeven.trigger_r if mg and mg.breakeven else None,
        )
        exact(
            "Breakeven trigger mode",
            "close",
            mg.breakeven.trigger_mode if mg and mg.breakeven else None,
        )
    # Enforce explicit fixed holding caps; not a guess at discretionary duration.
    from .schemas import INTERVAL_MS

    pe = s.position_exit
    for m in _matches(
        r"\b(?:max(?:imum)? holding (?:time|duration)|max(?:imum)? hold|exit after|close after)\s*:?\s*"
        + N
        + r"\s*(bars?|candles?|minutes?|hours?|days?)\b",
        t,
    ):
        value = float(m[1])
        unit = m[2].rstrip("s")
        ms = {"minute": 60000, "hour": 3600000, "day": 86400000}.get(unit)
        expected = value if ms is None else value * ms / INTERVAL_MS[s.market.timeframe]
        num(
            "Maximum holding duration (execution bars)",
            expected,
            pe.max_holding_bars if pe else None,
        )
    if _matches(
        r"\b(?:no fixed (?:take profit|target)|no take profit|without (?:a )?fixed (?:take profit|target))\b",
        t,
    ):
        exact("No fixed take profit", "none", tp.type)
    for m in _matches(
        r"\bexit when (?:candle )?close crosses (above|below) ema\s*\(?([0-9]+)\)?", t
    ):
        ids = {
            x.id
            for x in s.indicators
            if x.type == "EMA"
            and x.period == int(m[2])
            and x.timeframe in (None, s.market.timeframe)
        }
        # Only this unambiguous single-side phrasing; nested logic still requires review.
        if s.direction in ("long", "short"):
            group = getattr(pe, s.direction) if pe else None
            expected = "crosses_" + m[1]
            valid = bool(
                group
                and group.mode == "all"
                and any(
                    not isinstance(c, ConditionGroup)
                    and c.left == "close"
                    and c.operator == expected
                    and c.right in ids
                    for c in group.conditions
                )
            )
            add(
                "EMA condition exit",
                f"close {expected} EMA({m[2]})",
                group.model_dump() if group else None,
                valid,
            )
    # Dedup repeated identical clauses, preserve deterministic order.
    checks = list(
        {(x["field"], x["requested"], x["generated"]): x for x in checks}.values()
    )
    failed = [x for x in checks if x["status"] == "mismatch"]
    return {
        "status": "mismatch" if failed else "checked" if checks else "manual_review",
        "checks": checks,
        "matched": len(checks) - len(failed),
        "mismatched": len(failed),
        "scope": "Recognized explicit requirements only; entry conditions, exceptions and unrecognized wording still require human review.",
    }


class RequirementMismatch(ValueError):
    """A schema-valid candidate disagrees with an explicit user requirement."""


def assert_consistent(text, strategy):
    report = audit(text, strategy)
    if report["mismatched"]:
        errors = [
            f"{c['field']}: requested {c['requested']}, generated {c['generated']}"
            for c in report["checks"]
            if c["status"] == "mismatch"
        ]
        raise RequirementMismatch(
            "Explicit user requirement mismatch: " + "; ".join(errors)[:1600]
        )
    return report


def false_capability_question(text, questions):
    """Narrow repair trigger; never answers missing user choices automatically."""
    t = _text(text)
    sls = {
        float(m[1]) for m in _matches(r"\b(?:stop[- ]loss|sl)\s*:?\s*" + N + r"%", t)
    }
    risks = {float(m[1]) for m in _matches(r"\baccount risk\s*:?\s*" + N + r"%", t)}
    if (
        len(sls) == len(risks) == 1
        and questions
        and all(
            re.search(r"\bstop[- ]loss\b", q, re.I)
            and re.search(
                r"\b(?:account risk|risk of equity|risk of account|contradictory risk|implied)\b",
                q,
                re.I,
            )
            and not re.search(
                r"\b(?:timeframe|indicator|leverage|entry rule|symbol|trailing|partial)\b",
                q,
                re.I,
            )
            for q in questions
        )
    ):
        return "The user specified one initial price stop and one separate account-equity risk ceiling. These are independent, not contradictory. Re-evaluate target consistency and ask only about genuine missing choices."
    for question in questions:
        if (
            re.search(r"signal candle(?:'s|’s)?[ -](?:low|high)", t)
            and re.search(r"signal.candle", question, re.I)
            and re.search(
                r"unsupported|not supported|does not (?:currently )?support",
                question,
                re.I,
            )
        ):
            return "Signal-candle extreme stops are supported for all entry types: use risk.stop_loss.type=signal_candle, buffer_price_distance for USDT or buffer_percent for percent. Never substitute entry-relative stops."
        q = question.lower()
        if (
            any(2 <= int(x) <= 500 for x in re.findall(r"\bema\s*\(?\s*(\d+)\s*\)?", t))
            and re.search(r"\bema(?:\s*\(?\s*\d+\s*\)?)?\b", q)
            and re.search(
                r"not (?:currently )?(?:supported|available)|unsupported|does not (?:currently )?support",
                q,
            )
            and not re.search(
                r"\b(?:tick|order book|custom formula|nonstandard|intrabar)\b", q
            )
        ):
            return "EMA indicators with valid periods are supported. Do not claim EMA 20 or EMA 50 is unavailable. Ask only about genuine missing choices."
    if any(
        re.search(r"\b(?:scheduled|schedule)\b", q, re.I)
        and re.search(r"\bbreakeven\b|break even", q, re.I)
        and re.search(
            r"unsupported|not (?:currently )?support|does not (?:currently )?support|do not (?:currently )?support",
            q,
            re.I,
        )
        and not re.search(r"intrabar|same candle|tick-by-tick", q, re.I)
        for q in questions
    ) and re.search(r"breakeven|break even|move stop to entry", t):
        return "Scheduled breakeven is supported in V0.9.9 with touch or close trigger and next-bar activation. Preserve the rule; clarify only genuine missing choices."
    if len(questions) != 1:
        return None
    q = questions[0].lower()
    if (
        "bollinger" in t
        and "bollinger" in q
        and re.search(
            r"(?:not (?:currently )?(?:supported|available|include)|does not (?:currently )?(?:support|include)|do not (?:currently )?include|unsupported)",
            q,
        )
        and not re.search(r"\b(?:period|deviation|timeframe|anchor|formula)\b", q)
    ):
        return "Bollinger Bands are supported by this DSL. Re-evaluate the request, preserving all rules. Ask only about genuine missing choices."
    return None
