"""Recognized UTC entry-day clauses; no inferred calendar or holiday rules."""

import re

DAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
WEEKDAYS = DAYS[:5]
DAY_LIST = (
    r"(?:"
    + "|".join(DAYS)
    + r")(?:\s*(?:,\s*(?:and\s+)?|\band\s+)(?:"
    + "|".join(DAYS)
    + r"))*"
)


def clause_days(clause):
    c = (
        clause.strip()
        .lower()
        .strip(" .")
        .replace("don't", "do not")
        .replace("dont", "do not")
        .replace("week days", "weekdays")
    )
    c = re.sub(r"\b(?:thrusday|thurdsay|thursady)\b", "thursday", c)
    c = re.sub(r"\b(?:wensday|wednsday)\b", "wednesday", c)
    c = re.sub(
        r"\b(mon|tue|wed|thu|fri|sat|sun)\b",
        lambda m: DAYS[("mon", "tue", "wed", "thu", "fri", "sat", "sun").index(m[0])],
        c,
    )
    c = re.sub(r"\s+", " ", c)
    c = re.sub(r"\s*(?:\(utc\)|(?:in )?utc)$", "", c).strip()
    if re.fullmatch(
        r"(?:only (?:on )?weekdays|weekdays only|(?:trade|enter|open (?:new )?trades) only on weekdays|(?:do not|never) (?:trade|enter|open (?:new )?trades) on weekends|skip weekends)",
        c,
    ):
        return WEEKDAYS
    if re.fullmatch(
        r"(?:weekends only|only (?:on )?weekends|(?:trade|enter) only on weekends)", c
    ):
        return DAYS[5:]
    if re.fullmatch(
        r"(?:do not|never) (?:trade|enter|open (?:new )?trades) on saturday\s*(?:,\s*| and )sunday(?:\s+only on weekdays)?",
        c,
    ):
        return WEEKDAYS
    prefix = r"(?:trade only(?: on)?|only trade on|enter only on|allow new trade entries only on|allowed (?:entry )?days:)\s*"
    m = re.fullmatch(
        prefix
        + r"("
        + "|".join(DAYS)
        + r")\s*(?:to|through|[-–—])\s*("
        + "|".join(DAYS)
        + r")",
        c,
    )
    if m:
        a, z = map(DAYS.index, m.groups())
        return tuple(
            d
            for i, d in enumerate(DAYS)
            if (a <= i <= z if a <= z else i >= a or i <= z)
        )
    if re.fullmatch(prefix + DAY_LIST, c):
        return tuple(d for d in DAYS if re.search(r"\b" + d + r"\b", c))
    if re.fullmatch(
        r"(?:do not trade on|never trade on|skip trading on|do not enter on)\s*"
        + DAY_LIST,
        c,
    ):
        return tuple(d for d in DAYS if not re.search(r"\b" + d + r"\b", c))
    return None


def requested_days(text):
    """Return all recognized restrictions; callers reject conflicting clauses."""
    text = text.replace("**", "").replace("`", "")
    text = re.sub(r"\\+\s*(?=\n|$)", "", text)
    clauses = re.split(r"(?<!\d)\.|\.(?!\d)|[;\n]+", text)
    return [
        d for c in clauses if (d := clause_days(c.strip().lstrip("-* "))) is not None
    ]
