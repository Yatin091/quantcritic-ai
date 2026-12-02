"""Conservative canonical equivalence plus sampled signal diagnostics.
Only algebraically supported rewrites can earn a pass. Sample agreement alone cannot.
"""

import json
from fractions import Fraction
from .schemas import Strategy, operand_parts


def _key(x):
    return json.dumps(x, sort_keys=True, separators=(",", ":"))


def indicator_signature(i, timeframe):
    params = {
        "EMA": ("period",),
        "SMA": ("period",),
        "RSI": ("period",),
        "ATR": ("period",),
        "ADX": ("period",),
        "MACD": ("fast", "slow", "signal"),
        "BOLLINGER_BANDS": ("period", "stddev"),
        "SUPERTREND": ("period", "multiplier"),
        "DONCHIAN": ("period",),
        "STOCH_RSI": ("period", "stochastic_period", "smooth_k", "smooth_d"),
        "VWAP": (),
        "STRUCTURE_BIAS": (),
        "RANGE_POSITION": (),
    }
    return [i.type, i.timeframe or timeframe, *[getattr(i, k) for k in params[i.type]]]


def fingerprint(data):
    s = Strategy.model_validate(data)
    d = s.model_dump(mode="json")
    d.pop("name", None)
    ids = {i.id: indicator_signature(i, s.market.timeframe) for i in s.indicators}
    if len(ids) != len(s.indicators):
        return d  # never collapse invalid duplicate identities
    # Preserve the implicit first ATR used for ATR stops even if declaration order changes.
    if s.risk.stop_loss.type == "atr":
        d["stop_atr_signature"] = next(
            ids[i.id] for i in s.indicators if i.type == "ATR"
        )
    if (
        s.risk.exit_management
        and s.risk.exit_management.trailing_stop
        and s.risk.exit_management.trailing_stop.atr_id
    ):
        d["risk"]["exit_management"]["trailing_stop"]["atr_id"] = ids[
            s.risk.exit_management.trailing_stop.atr_id
        ]
    sl, tp = s.risk.stop_loss, s.risk.take_profit
    if tp.type == "none":
        d["risk"]["take_profit"] = {"type": "none"}
    if sl.type == "percent" and tp.type in ("percent", "risk_reward"):
        pct = (
            Fraction(str(tp.value)) * Fraction(str(sl.value))
            if tp.type == "risk_reward"
            else Fraction(str(tp.value))
        )
        d["risk"]["take_profit"] = {
            "type": "equivalent_price_percent",
            "value": str(pct),
        }

    def operand(v, extra=0):
        if not isinstance(v, str):
            return ["number", float(v)]
        k, n = operand_parts(v)
        root, _, component = k.partition(".")
        if root not in ids:
            return ["field", root, n + extra]
        sig = ids[root]
        if sig[0] == "STOCH_RSI" and not component:
            component = "k"
        return ["indicator", sig, component, n + extra]

    flip = {
        "less_than": "greater_than",
        "greater_than": "less_than",
        "less_or_equal": "greater_or_equal",
        "greater_or_equal": "less_or_equal",
        "equal_to": "equal_to",
        "crosses_above": "crosses_below",
        "crosses_below": "crosses_above",
    }

    def atom(a, op, b):
        # The implemented Supertrend direction series contains only -1/+1 or NaN.
        if (
            a[0] == "indicator"
            and a[1][0] == "SUPERTREND"
            and a[2] == "direction"
            and b == ["number", 0.0]
        ):
            if op in ("greater_than", "greater_or_equal"):
                op, b = "equal_to", ["number", 1.0]
            elif op in ("less_than", "less_or_equal"):
                op, b = "equal_to", ["number", -1.0]
        if (
            b[0] == "indicator"
            and b[1][0] == "SUPERTREND"
            and b[2] == "direction"
            and a == ["number", 0.0]
        ):
            return atom(b, flip[op], a)
        if _key(a) > _key(b):
            a, b, op = b, a, flip[op]
        return ["cmp", op, a, b]

    def group(mode, children):
        if mode == "not":
            return ["not", children[0]]
        flat = []
        for child in children:
            if child[0] == mode:
                flat.extend(child[1:])
            else:
                flat.append(child)
        unique = {_key(c): c for c in flat}
        values = [unique[k] for k in sorted(unique)]
        return values[0] if len(values) == 1 else [mode, *values]

    def condition(c, under_not=False):
        if "conditions" in c:
            mode = c["mode"]
            return group(
                mode,
                [condition(x, under_not or mode == "not") for x in c["conditions"]],
            )
        a, b, op = c["left"], c["right"], c["operator"]
        if op.startswith("crosses") and not under_not:
            # In a positive boolean context, both forms have the same TRUE set even
            # during NaN warm-up. Under NOT retain original three-valued evaluation.
            up = op == "crosses_above"
            return group(
                "all",
                [
                    atom(
                        operand(a, 1),
                        "less_or_equal" if up else "greater_or_equal",
                        operand(b, 1),
                    ),
                    atom(operand(a), "greater_than" if up else "less_than", operand(b)),
                ],
            )
        return atom(operand(a), op, operand(b))

    for k in ("entry", "bias"):
        if d[k]:
            d[k] = condition(d[k])
    if d["entries"]:
        d["entries"] = {k: condition(v) for k, v in d["entries"].items()}
    if d.get("position_exit"):
        for side in ("long", "short"):
            if d["position_exit"][side]:
                d["position_exit"][side] = condition(d["position_exit"][side])
    d["indicators"] = sorted(ids.values(), key=_key)
    return d


def signal_probe(expected, actual, count=3000):
    """Compare raw eligible direction signals before position gating. No external data.
    Not a proof of equivalence, particularly for rare/equality-boundary patterns.
    """
    import pandas as pd
    from .market_data import demo
    from .multitimeframe import Timeline, needs_timeline
    from .indicators import features
    from .backtester import evaluate

    a, b = map(Strategy.model_validate, (expected, actual))
    if (
        a.market != b.market
        or a.schedule
        or b.schedule
        or a.all_steps()
        or b.all_steps()
        or a.trading_window
        or b.trading_window
        or a.effective_weekdays()
        or b.effective_weekdays()
        or a.effective_daily_limit()
        or b.effective_daily_limit()
    ):
        return {
            "status": "not_applicable",
            "reason": "Different market or stateful schedule/sequence",
        }
    candles = demo(a.market, count)
    df = pd.DataFrame([c.model_dump() for c in candles])
    sets = []
    for s in (a, b):
        f = Timeline(s, candles).features(df) if needs_timeline(s) else features(df, s)
        hits = set()
        for i, c in enumerate(candles):
            if evaluate(s.bias, f, i) is not True:
                continue
            if s.entries:
                l = evaluate(s.entries.long, f, i) is True
                sh = evaluate(s.entries.short, f, i) is True
                if l != sh:
                    hits.add((c.timestamp, "long" if l else "short"))
            elif evaluate(s.entry, f, i) is True:
                hits.add((c.timestamp, s.direction))
        sets.append(hits)
    x, y = sets
    return {
        "status": "sample_match" if x == y else "sample_mismatch",
        "candles": count,
        "expected_signals": len(x),
        "actual_signals": len(y),
        "missing_signals": len(x - y),
        "extra_signals": len(y - x),
        "first_missing": sorted(x - y)[:5],
        "first_extra": sorted(y - x)[:5],
        "warning": "Finite synthetic signal probe, not equivalence proof or market performance.",
    }
