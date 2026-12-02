"""Explicit, bounded research predicates. No model prose is trusted as executable logic."""

from .schemas import Condition, ConditionGroup, operand_parts
from .semantic_equivalence import indicator_signature

FLIP = {
    "greater_than": "less_than",
    "less_than": "greater_than",
    "greater_or_equal": "less_or_equal",
    "less_or_equal": "greater_or_equal",
    "equal_to": "equal_to",
    "crosses_above": "crosses_below",
    "crosses_below": "crosses_above",
}


def directional(spec, original):
    return original.direction == "both" and spec.indicator != "ADX"


def side_rules(spec, original, name):
    """For both, provider operator/threshold specifies LONG; SHORT is its mirror."""
    sides = ("long", "short") if original.direction == "both" else (original.direction,)
    out = {}
    for side in sides:
        op = spec.operator
        threshold = spec.threshold
        if side == "short" and directional(spec, original):
            op = FLIP[op]
            if threshold is not None:
                threshold = round(
                    (1 if spec.indicator == "RANGE_POSITION" else 100) - threshold, 12
                )
        out[side] = Condition(
            left="close" if spec.indicator in ("EMA", "SMA") else name,
            operator=op,
            right=name if threshold is None else threshold,
        )
    return out


def describe(spec, original):
    name = f"{spec.indicator}({spec.period})"
    if spec.timeframe and spec.timeframe != original.market.timeframe:
        name += f" {spec.timeframe}"
    rules = side_rules(spec, original, name)

    def label(c):
        op = ">" if c.operator == "greater_than" else "<"
        return (
            f"{'Price' if c.left == 'close' else c.left} {op} {c.right:g}"
            if isinstance(c.right, (int, float))
            else f"Price {op} {c.right}"
        )

    labels = {s: label(c) for s, c in rules.items()}
    if len(labels) == 2 and labels["long"] == labels["short"]:
        title = labels["long"] + " (both sides)"
    elif len(labels) == 2:
        title = "LONG " + labels["long"] + " | SHORT " + labels["short"]
    else:
        title = next(iter(labels.values()))
    concept = {
        "EMA": "moving-average alignment",
        "SMA": "moving-average alignment",
        "ADX": "trend-strength gating (not trend direction)",
        "RSI": "momentum gating",
        "RANGE_POSITION": "confirmed swing-range location",
    }[spec.indicator]
    return (
        title,
        f"Test {concept}: {title}. Existing entry and risk rules remain unchanged.",
        labels,
    )


def static_conflicts(original, spec, new_indicator):
    """Prove only simple AND constraints on matching operands. OR/NOT are not guessed."""
    signatures = {
        i.id: tuple(indicator_signature(i, original.market.timeframe))
        for i in [*original.indicators, new_indicator]
    }

    def val(v):
        if not isinstance(v, str):
            return ("number", float(v))
        key, offset = operand_parts(v)
        root, _, part = key.partition(".")
        return (
            ("indicator", signatures[root], part, offset)
            if root in signatures
            else ("field", key, offset)
        )

    def atom(c):
        a, b, op = val(c.left), val(c.right), c.operator
        op = {"crosses_above": "greater_than", "crosses_below": "less_than"}.get(op, op)
        if a[0] == "number" or (b[0] != "number" and repr(a) > repr(b)):
            a, b, op = b, a, FLIP[op]
        return a, op, b

    def leaves(group):
        if group is None:
            return
        if group.mode == "all":
            for c in group.conditions:
                if isinstance(c, Condition):
                    yield c
                else:
                    yield from leaves(c)

    def interval(op, v):
        if op == "greater_than":
            return (v, False, float("inf"), False)
        if op == "greater_or_equal":
            return (v, True, float("inf"), False)
        if op == "less_than":
            return (-float("inf"), False, v, False)
        if op == "less_or_equal":
            return (-float("inf"), False, v, True)
        return (v, True, v, True)

    def relation(old, new):
        a, op, b = old
        x, oq, y = new
        if a != x:
            return None
        if b[0] == "number" and y[0] == "number":
            l, li, h, hi = interval(op, b[1])
            m, mi, n, ni = interval(oq, y[1])
            low = max(l, m)
            high = min(h, n)
            if low > high or (
                low == high
                and not (
                    (low != l or li)
                    and (low != m or mi)
                    and (high != h or hi)
                    and (high != n or ni)
                )
            ):
                return "contradictory"
            if (l > m or l == m and (not li or mi)) and (
                h < n or h == n and (not hi or ni)
            ):
                return "redundant"
        elif b == y:
            sets = {
                "greater_than": {1},
                "less_than": {-1},
                "greater_or_equal": {0, 1},
                "less_or_equal": {-1, 0},
                "equal_to": {0},
            }
            p, q = sets[op], sets[oq]
            if not p & q:
                return "contradictory"
            if p <= q:
                return "redundant"
        return None

    result = {}
    for side, c in side_rules(spec, original, new_indicator.id).items():
        group = getattr(original.entries, side) if original.entries else original.entry
        found = {
            relation(atom(old), atom(c))
            for old in [*leaves(original.bias), *leaves(group)]
        }
        if "contradictory" in found:
            result[side] = "contradictory"
        elif "redundant" in found:
            result[side] = "redundant"
    return result
