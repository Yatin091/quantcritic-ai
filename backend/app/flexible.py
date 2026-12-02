"""Closed-clause interpreter. Every clause must be understood; no fuzzy execution."""

import re
from .schemas import Strategy
from .schedule_days import clause_days
from .strategy_titles import professional_title

N = r"\d+(?:\.\d+)?"
TF = r"1m|5m|15m|30m|1h|4h|1d"


def flexible_strategy(text):
    from .structured_ema import parse_structured_ema

    exact = parse_structured_ema(text)
    if exact is not None:
        return exact
    # Normalize only formatting; do not remove arbitrary instructions.
    s = (
        text.strip()
        .lower()
        .replace("**", "")
        .replace("`", "")
        .replace("−", "-")
        .replace("–", "-")
    )
    s = re.sub(r"\\+\s*(?=\n|$)", "", s)
    s = re.sub(r"(?m)^\s*[-*]\s+", "", s)
    s = re.sub(r"(?m)^\s*entry rules \((long|short) only\)\s*:\s*$", r"\1 only.", s)
    s = re.sub(
        r"(?m)^\s*(?:entry rules|risk management|restrictions|filters)\s*:\s*$", "", s
    )
    s = re.sub(r"(?<=\d),(?=\d{3}\b)", "", s)
    mtf = mtf_strategy(" ".join(s.split()))
    if mtf is not None:
        return mtf
    mtf_clauses = [
        c.strip() for c in re.split(r"(?<!\d)\.|\.(?!\d)|[;\n]+", s) if c.strip()
    ]
    calendar = [clause_days(c) for c in mtf_clauses if clause_days(c) is not None]
    if calendar:
        mtf = mtf_strategy(
            ". ".join(c for c in mtf_clauses if clause_days(c) is None) + "."
        )
        if mtf is not None:
            if len(set(calendar)) != 1:
                raise ValueError("Conflicting UTC entry weekdays")
            mtf["allowed_weekdays"] = list(calendar[0])
            return Strategy.model_validate(mtf).model_dump(mode="json")
    clauses = [
        re.sub(r"\s+", " ", c).strip(" .")
        for c in re.split(r"(?<!\d)\.|\.(?!\d)|[;\n]+", s)
        if c.strip(" .\n")
    ]
    fields = {}
    rules = []
    exit_rules = []
    indicators = []

    def put(k, v):
        if k in fields and fields[k] != v:
            raise ValueError("Conflicting " + k + " instructions")
        fields[k] = v

    def match(p, c):
        return re.fullmatch(p, c)

    def indicator(typ, period, tf=None):
        key = f"{typ.lower()}_{period}" + (f"_{tf}" if tf else "")
        if not any(x["id"] == key for x in indicators):
            indicators.append(
                {
                    "id": key,
                    "type": typ,
                    "period": int(period),
                    **({"timeframe": tf} if tf else {}),
                }
            )
        return key

    for c in clauses:
        if not c:
            continue
        if m := match(
            rf"(?:backtest|trade) ([a-z0-9]{{3,20}}usdt)(?: binance(?: usdt-m)? futures)? (?:on|using) (?:the )?({TF}|\d+[- ]minute|\d+[- ]hour)(?: timeframe)?",
            c,
        ):
            sym, tf = m.groups()
            tf = tf.replace("-", " ").replace(" minute", "m").replace(" hour", "h")
            put("symbol", sym.upper())
            put("tf", tf)
        elif m := match(r"(?:direction:\s*)?(long|short) only", c):
            put("direction", m[1])
        elif m := match(
            rf"(?:candle )?close(?:s)? (above|below) (ema|sma)\s*\(?([0-9]+)\)?(?: on ({TF}))?",
            c,
        ):
            rules.append(
                {
                    "left": "close",
                    "operator": "greater_than" if m[1] == "above" else "less_than",
                    "right": indicator(m[2].upper(), m[3], m[4]),
                }
            )
        elif m := match(
            rf"(adx|rsi)\s*\(?([0-9]+)\)? (above|below) ({N})(?: on ({TF}))?", c
        ):
            if not 0 <= float(m[4]) <= 100:
                raise ValueError("Oscillator threshold outside 0–100")
            rules.append(
                {
                    "left": indicator(m[1].upper(), m[2], m[5]),
                    "operator": "greater_than" if m[3] == "above" else "less_than",
                    "right": float(m[4]),
                }
            )
        elif m := match(
            r"(?:candle )?close(?:s)? (above|below) previous (\d+) candle (high|low)", c
        ):
            rules.append(
                {
                    "left": "close",
                    "operator": "greater_than" if m[1] == "above" else "less_than",
                    "right": indicator("DONCHIAN", m[2])
                    + (".upper[1]" if m[3] == "high" else ".lower[1]"),
                }
            )
        elif m := match(rf"rsi\s*\(?([0-9]+)\)? crosses (above|below) ({N})", c):
            if not 0 <= float(m[3]) <= 100:
                raise ValueError("RSI threshold outside 0–100")
            rules.append(
                {
                    "left": indicator("RSI", m[1]),
                    "operator": "crosses_" + m[2],
                    "right": float(m[3]),
                }
            )
        elif m := match(
            r"ema\s*\(?([0-9]+)\)? crosses (above|below) ema\s*\(?([0-9]+)\)?", c
        ):
            rules.append(
                {
                    "left": indicator("EMA", m[1]),
                    "operator": "crosses_" + m[2],
                    "right": indicator("EMA", m[3]),
                }
            )
        elif m := match(
            rf"exit when rsi\s*\(?([0-9]+)\)? crosses (above|below) ({N})", c
        ):
            if not 0 <= float(m[3]) <= 100:
                raise ValueError("RSI threshold outside 0–100")
            exit_rules.append(
                {
                    "left": indicator("RSI", m[1]),
                    "operator": "crosses_" + m[2],
                    "right": float(m[3]),
                }
            )
        elif m := match(
            r"ema\s*\(?([0-9]+)\)? exit crosses (above|below) ema\s*\(?([0-9]+)\)?", c
        ):
            exit_rules.append(
                {
                    "left": indicator("EMA", m[1]),
                    "operator": "crosses_" + m[2],
                    "right": indicator("EMA", m[3]),
                }
            )
        elif m := match(
            r"exit when (?:candle )?close crosses (above|below) ema\s*\(?([0-9]+)\)?", c
        ):
            exit_rules.append(
                {
                    "left": "close",
                    "operator": "crosses_" + m[1],
                    "right": indicator("EMA", m[2]),
                }
            )
        elif m := match(
            rf"(?:max(?:imum)? holding (?:time|duration)|exit after|close after)\s*:?\s*({N})\s*(bars?|candles?|minutes?|hours?|days?)",
            c,
        ):
            put("hold", (float(m[1]), m[2].rstrip("s")))
        elif c in ("no fixed target", "no fixed take profit", "no take profit"):
            put("no_target", True)
        elif m := match(
            rf"(?:account risk|risk budget|risk per trade)\s*:?\s*(?:\$\s*({N})|({N})\s*usdt)",
            c,
        ):
            put("cash_risk", float(m[1] or m[2]))
        elif m := match(
            rf"(?:stop[- ]loss|sl)\s*:?\s*({N})\s*usdt price (?:points|distance|movement)",
            c,
        ):
            put("sl", float(m[1]))
            put("unit", "price_distance")
        elif m := match(
            rf"(?:take[- ]profit|tp|target)\s*:?\s*({N})\s*usdt price (?:points|distance|movement)",
            c,
        ):
            put("tp_distance", float(m[1]))
        elif m := match(
            rf"(?:stop[- ]loss|sl)\s*:?\s*({N})\s*(usdt|%)\s*(below|above) (?:the )?signal candle(?:'s|’s)? (low|high)",
            c,
        ):
            if (m[3], m[4]) not in (("below", "low"), ("above", "high")):
                return None
            put("sl", 1.0)
            put("unit", "signal_candle")
            put("signal_side", m[4])
            put("signal_buffer", (m[2], float(m[1])))
        elif c in (
            "stop loss at signal candle low",
            "stop loss at signal candle high",
            "stop loss at signal candle extreme",
        ):
            put("sl", 1.0)
            put("unit", "signal_candle")
            put("signal_side", c.split()[-1])
        elif m := match(
            rf"(?:stop[- ]loss(?: type:\s*percent, value)?|sl)\s*:?\s*({N})%", c
        ):
            put("sl", float(m[1]))
            put("unit", "percent")
        elif m := match(rf"stop[- ]loss type:\s*percent, value:\s*({N})", c):
            put("sl", float(m[1]))
            put("unit", "percent")
        elif m := match(rf"(?:stop[- ]loss|sl)\s*:?\s*({N}) (ticks|points)", c):
            put("sl", float(m[1]))
            put("unit", "points")
            put("sl_points_unit", m[2])
        elif m := match(rf"(?:stop[- ]loss|sl)\s*:?\s*({N}) pips", c):
            put("sl", float(m[1]))
            put("unit", "fixed_pips")
        elif m := match(
            rf"(?:pip size|one pip equals|1 pip equals)\s*:?\s*({N}) usdt", c
        ):
            put("pip_size", float(m[1]))
        elif m := match(
            rf"(?:point size|one point equals|1 point equals)\s*:?\s*({N}) usdt", c
        ):
            put("point_size", float(m[1]))
        elif m := match(rf"(?:take[- ]profit|tp|target)\s*:?\s*({N})\s*r", c):
            put("rr", float(m[1]))
        elif m := match(rf"take[- ]profit type:\s*risk_reward, value:\s*({N})", c):
            put("rr", float(m[1]))
        elif m := match(
            rf"(?:take[- ]profit|tp|target)\s*:?\s*({N})%(?: (?:above|below) entry)?", c
        ):
            put("tp_pct", float(m[1]))
        elif m := match(
            rf"(?:take[- ]profit|tp|target)\s*:?\s*({N}) (ticks|points)", c
        ):
            put("tp_ticks", float(m[1]))
            put("tp_points_unit", m[2])
        elif m := match(rf"(?:take[- ]profit|tp|target)\s*:?\s*({N}) pips", c):
            put("tp_pips", float(m[1]))
        elif m := match(
            rf"(?:risk-to-reward(?: ratio)?|risk reward|rr)\s*:?\s*1\s*:\s*({N})", c
        ):
            put("rr", float(m[1]))
        elif m := match(
            rf"(?:account risk(?: percentage)?|risk)\s*:?\s*({N})%(?: of (?:current )?account equity(?: per trade)?)?",
            c,
        ):
            put("risk", float(m[1]))
        elif m := match(
            rf"(?:max(?:imum)? (?:notional )?exposure|maximum notional multiple)\s*:?\s*({N})x?",
            c,
        ):
            put("cap", float(m[1]))
        elif m := match(
            rf"(?:after|at) (?:1\s*:\s*)?({N})\s*r make trade breakeven", c
        ):
            put("be", (float(m[1]), "touch"))
        elif m := match(
            rf"(?:move (?:the )?stop(?: loss)? to entry|breakeven) when price touches ({N})\s*r(?:, effective (?:from )?next candle)?",
            c,
        ):
            put("be", (float(m[1]), "touch"))
        elif m := match(rf"breakeven at ({N})\s*r on candle close", c):
            put("be", (float(m[1]), "close"))
        elif m := match(
            rf"profit lock at ({N})\s*r: move stop to \+?({N})\s*r on (touch|close)", c
        ):
            key = "lock_" + str(float(m[1]))
            put(key, (float(m[1]), float(m[2]), m[3]))
        elif m := match(
            rf"trail stop by ({N})\s*r after ({N})\s*r (touch|close) using (favorable extreme|close)",
            c,
        ):
            put("trail", (float(m[1]), float(m[2]), m[3], m[4].replace(" ", "_")))
        elif m := match(
            rf"(?:after|at) (?:1\s*:\s*)?({N})\s*r (?:move|trail) (?:the )?(?:stop(?: loss)?|sl) to (?:positive |\+)?({N})\s*r",
            c,
        ):
            put("lock_" + str(float(m[1])), (float(m[1]), float(m[2]), "touch"))
        elif (days := clause_days(c)) is not None:
            put("allowed_weekdays", list(days))
        elif c == "no leverage":
            put("cap", 1.0)
        elif m := match(
            r"(?:daily utc candle at|every day,? (?:use|identify) the candle opening at) (\d{2}:\d{2})(?: utc)?",
            c,
        ):
            put("time", m[1])
        elif m := match(
            r"every day,? wait for the (\d{2}:\d{2})-(\d{2}:\d{2}) utc candle to close",
            c,
        ):
            put("time", m[1])
            put("close_time", m[2])
        elif c in (
            "bullish long, bearish short, doji skip",
            "enter long if bullish, short if bearish, and skip if doji",
            "if bullish, enter long; if bearish, enter short; skip doji",
        ):
            put("dynamic", True)
        elif c in (
            "one trade per utc day",
            "maximum one trade per utc day",
            "maximum one trade per utc calendar day",
            "one trade per utc day, reset at 00:00 utc",
        ):
            put("daily", True)
        elif c in (
            "one open position",
            "only one open position at a time",
            "only one open position at a time; skip the daily signal if a position remains open",
            "allow one open position at a time",
            "skip the daily signal if a position remains open",
            "reset at 00:00 utc",
        ):
            pass
        elif c in (
            "one point equals one binance price tick",
            "one point equals one binance exchange price tick",
            "fetch the actual ticksize dynamically from binance exchangeinfo",
        ):
            put("tick", True)
        elif c in (
            "next candle open",
            "enter at the next candle's open",
            "execute at the next candle's open",
            "enter at the next candle open",
        ):
            put("execution", True)
        elif c == "no indicators, market structure, or additional entry conditions":
            put("no_indicators", True)
        elif c in (
            "use confirmed candles only",
            "do not introduce additional filters",
            "do not add extra filters",
            "include trading fees and slippage",
            "generate valid executable dsl",
            "generate valid executable dsl for a two-year historical backtest",
        ):
            pass
        else:
            return None
    if not all(k in fields for k in ("symbol", "tf", "sl", "unit", "execution")) or (
        "risk" in fields and "cash_risk" in fields
    ):
        return None
    f = fields
    if f["sl"] <= 0:
        raise ValueError("Stop loss must be positive")
    d = {
        "name": "Local scheduled strategy"
        if "time" in f
        else "Local indicator strategy",
        "market": {"symbol": f["symbol"], "timeframe": f["tf"]},
        "risk": {
            "account_risk_percent": None if "cash_risk" in f else f.get("risk", 1),
            "account_risk_usdt": f.get("cash_risk"),
            "max_notional_multiple": f.get("cap", 1),
        },
        "execution": "next_candle_open",
    }
    r = d["risk"]
    if "time" in f:
        if (
            exit_rules
            or any(k in f for k in ("no_target", "tp_pips", "pip_size", "point_size"))
            or rules
            or "direction" in f
            or not f.get("dynamic")
            or not f.get("daily")
            or "tp_pct" in f
        ):
            return None
        if f["unit"] == "points" and "tp_ticks" in f and "tp_distance" not in f:
            if not f.get("tick") and {
                f.get("sl_points_unit"),
                f.get("tp_points_unit"),
            } != {"ticks"}:
                return None
            if "rr" in f and abs(f["tp_ticks"] / f["sl"] - f["rr"]) > 1e-9:
                raise ValueError("Inconsistent tick distances and risk/reward")
            r.update(
                point_size_source="exchange_tick_size",
                stop_loss={"type": "fixed_points", "value": f["sl"]},
                take_profit={"type": "fixed_points", "value": f["tp_ticks"]},
            )
        elif (
            f["unit"] == "price_distance"
            and "tp_distance" in f
            and "tp_ticks" not in f
            and not f.get("tick")
        ):
            if "rr" in f and abs(f["tp_distance"] / f["sl"] - f["rr"]) > 1e-9:
                raise ValueError("Inconsistent price distances and risk/reward")
            r.update(
                stop_loss={"type": "price_distance", "value": f["sl"]},
                take_profit={"type": "price_distance", "value": f["tp_distance"]},
            )
        else:
            return None
        if "hold" in f:
            from .schemas import INTERVAL_MS

            value, unit = f["hold"]
            duration = {"minute": 60000, "hour": 3600000, "day": 86400000}.get(unit)
            bars = (
                value if duration is None else value * duration / INTERVAL_MS[f["tf"]]
            )
            if not bars.is_integer():
                raise ValueError("Holding duration must align to execution candles")
            d["position_exit"] = {"max_holding_bars": int(bars)}
        if "close_time" in f:
            from .schemas import INTERVAL_MS

            hh, mm = map(int, f["time"].split(":"))
            end = (hh * 60 + mm + INTERVAL_MS[f["tf"]] // 60000) % 1440
            if f["close_time"] != f"{end // 60:02d}:{end % 60:02d}":
                raise ValueError("Signal close time disagrees with timeframe")
        d.update(
            direction="dynamic",
            schedule={
                "candle_open_time": f["time"],
                **(
                    {"allowed_weekdays": f["allowed_weekdays"]}
                    if "allowed_weekdays" in f
                    else {}
                ),
            },
        )
    else:
        if (
            f.get("no_indicators")
            or not rules
            or "direction" not in f
            or f["unit"]
            not in (
                "percent",
                "price_distance",
                "signal_candle",
                "points",
                "fixed_pips",
            )
            or any(k in f for k in ("dynamic",))
        ):
            return None
        if f.get("signal_side") not in (
            None,
            "extreme",
            "low" if f["direction"] == "long" else "high",
        ):
            return None
        if not any(
            k in f
            for k in ("rr", "tp_pct", "tp_distance", "tp_ticks", "tp_pips", "no_target")
        ):
            return None
        if sum(k in f for k in ("tp_distance", "tp_ticks", "tp_pips")) > 1:
            return None
        if any(k in f for k in ("tp_ticks", "tp_pips")) and any(
            k in f for k in ("rr", "tp_pct")
        ):
            return None
        if f["unit"] == "points" or "tp_ticks" in f:
            units = {f.get("sl_points_unit"), f.get("tp_points_unit")} - {None}
            if f.get("point_size") is not None:
                if "ticks" in units or f.get("tick"):
                    return None
                r.update(point_size_source="manual", point_size=f["point_size"])
            elif units == {"ticks"} or f.get("tick"):
                r["point_size_source"] = "exchange_tick_size"
            else:
                return None
        elif "point_size" in f or f.get("tick"):
            return None
        if f["unit"] == "fixed_pips" or "tp_pips" in f:
            if "pip_size" not in f:
                return None
            r["pip_size"] = f["pip_size"]
        elif "pip_size" in f:
            return None
        if f.get("no_target") and any(
            k in f for k in ("rr", "tp_pct", "tp_distance", "tp_ticks", "tp_pips")
        ):
            raise ValueError("Conflicting fixed target and no target")
        if "tp_distance" in f and any(k in f for k in ("rr", "tp_pct")):
            return None
        if (
            "tp_pct" in f
            and "rr" in f
            and (f["unit"] != "percent" or abs(f["tp_pct"] - f["rr"] * f["sl"]) > 1e-9)
        ):
            raise ValueError("Inconsistent target and risk/reward")
        if f.get("no_target"):
            tp = {"type": "none"}
        elif "tp_distance" in f:
            tp = {"type": "price_distance", "value": f["tp_distance"]}
        elif "tp_ticks" in f:
            tp = {"type": "fixed_points", "value": f["tp_ticks"]}
        elif "tp_pips" in f:
            tp = {"type": "fixed_pips", "value": f["tp_pips"]}
        elif "rr" in f:
            tp = {"type": "risk_reward", "value": f["rr"]}
        elif f["unit"] == "percent":
            tp = {"type": "risk_reward", "value": f["tp_pct"] / f["sl"]}
        else:
            tp = {"type": "percent", "value": f["tp_pct"]}
        d.update(
            direction=f["direction"],
            indicators=indicators,
            entry={"mode": "all", "conditions": rules},
        )
        r.update(
            stop_loss={
                "type": "fixed_points" if f["unit"] == "points" else f["unit"],
                "value": f["sl"],
            },
            take_profit=tp,
        )
        if len(exit_rules) > 1:
            return None  # AND/OR for multiple exits must be explicit via provider
        if exit_rules or "hold" in f:
            pe = {}
            if exit_rules:
                pe[f["direction"]] = {"mode": "all", "conditions": exit_rules}
            if "hold" in f:
                from .schemas import INTERVAL_MS

                value, unit = f["hold"]
                duration = {"minute": 60000, "hour": 3600000, "day": 86400000}.get(unit)
                bars = (
                    value
                    if duration is None
                    else value * duration / INTERVAL_MS[f["tf"]]
                )
                if not bars.is_integer():
                    raise ValueError("Holding duration must align to execution candles")
                pe["max_holding_bars"] = int(bars)
            d["position_exit"] = pe
    if "signal_buffer" in f:
        unit, buffer = f["signal_buffer"]
        r["stop_loss"][
            "buffer_price_distance" if unit == "usdt" else "buffer_percent"
        ] = buffer
    if "time" not in f:
        if "allowed_weekdays" in f:
            d["allowed_weekdays"] = f["allowed_weekdays"]
        if f.get("daily"):
            d["max_trades_per_day"] = 1
    mg = {}
    if "be" in f:
        mg["breakeven"] = {"trigger_r": f["be"][0], "trigger_mode": f["be"][1]}
    locks = sorted(v for k, v in f.items() if k.startswith("lock_"))
    if locks:
        mg["stop_locks"] = [
            {"trigger_r": a, "lock_r": b, "trigger_mode": mode} for a, b, mode in locks
        ]
    if "trail" in f:
        value, activation, mode, basis = f["trail"]
        mg["trailing_stop"] = {
            "type": "risk_multiple",
            "value": value,
            "activation_r": activation,
            "activation_mode": mode,
            "basis": basis,
        }
    if mg:
        r["exit_management"] = mg
    return professional_title(Strategy.model_validate(d).model_dump(mode="json"))


def mtf_strategy(text):
    p = rf"trade ([a-z0-9]{{3,20}}usdt) long only\. require bullish break-based market structure on (?:the )?({TF})(?: timeframe)? using swing length (\d+)\. maintain bullish bias throughout the setup\. detect a sell-side liquidity sweep on ({TF})\. (?:then )?wait for bullish choch on ({TF}) within (\d+) candles, bullish fvg(?: on ({TF}))? within (\d+) candles and fvg retest with bullish directional close within (\d+) candles\. enter at next ({TF}) candle open\. stop loss ({N}) percent below swept low\. target ({N})r\. risk ({N}) percent of equity\. invalidate setup if a ({TF}) candle closes below swept low\. no leverage\."
    m = re.fullmatch(p, text)
    if not m:
        return None
    (
        symbol,
        htf,
        swing,
        setup,
        tf,
        choch,
        gap_tf,
        gap,
        retest,
        execution,
        buffer,
        rr,
        risk,
        invalid,
    ) = m.groups()
    if execution != tf or invalid != tf or (gap_tf and gap_tf != tf):
        return None

    def event(id, event, tf, bars=20, **extra):
        return dict(
            id=id,
            event=event,
            timeframe=tf,
            direction="bullish",
            within_bars=int(bars),
            **extra,
        )

    return professional_title(
        Strategy.model_validate(
            dict(
                name="Local multi-timeframe SMC",
                market=dict(symbol=symbol.upper(), timeframe=tf),
                direction="long",
                swing_length=int(swing),
                indicators=[dict(id="htf_bias", type="STRUCTURE_BIAS", timeframe=htf)],
                bias=dict(
                    mode="all",
                    conditions=[dict(left="htf_bias", operator="equal_to", right=1)],
                ),
                sequence=[
                    event("sweep", "liquidity_sweep", setup),
                    event("structure", "choch", tf, choch),
                    event("gap", "fvg", tf, gap),
                    event("retest", "zone_retest", tf, retest, reference="$gap.zone"),
                ],
                risk=dict(
                    account_risk_percent=float(risk),
                    max_notional_multiple=1,
                    stop_loss=dict(
                        type="reference_level",
                        reference="$sweep.low",
                        buffer_percent=float(buffer),
                    ),
                    take_profit=dict(type="risk_reward", value=float(rr)),
                ),
                invalidation=dict(condition="close_below", reference="$sweep.low"),
            )
        ).model_dump(mode="json")
    )
