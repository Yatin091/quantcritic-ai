"""Resolve a bounded set of explicit replacement clauses without discarding other rules.
Unknown edits are refused, not sent to a validator with contradictory requirements.
"""

from __future__ import annotations
import re

NUM = r"\d+(?:\.\d+)?"


def resolve(text: str) -> tuple[str, list[str]]:
    marker = list(re.finditer(r"(?im)(?:^|(?<=[.;\n]))\s*correction\s*:\s*", text))
    if not marker:
        return text, []
    error = [
        "The correction is ambiguous or uses an unsupported edit format. Rewrite the complete final strategy with only the intended rules."
    ]
    if len(marker) != 1:
        return text, error
    base = text[: marker[0].start()].strip()
    suffix = text[marker[0].end() :].strip()
    # Require the entire suffix to fit recognized edit clauses. No arbitrary truncation.
    suffix = (
        re.sub(
            r"(?i)\s*\.\s*(?:baaki rules unchanged rakho|keep (?:all )?(?:the )?(?:other|remaining) rules unchanged)\s*\.?\s*$",
            "",
            suffix,
        )
        .strip()
        .rstrip(".")
    )
    clauses = re.split(
        r"\s*,\s*|\s+(?:aur|and)\s+|\s*;\s*|\s*\n\s*|(?<!\d)\.\s+|\.(?!\d)\s+",
        suffix,
        flags=re.I,
    )
    used = set()
    for clause in clauses:
        c = clause.strip().rstrip(".")
        ema = re.fullmatch(
            r"ema\s*\(?\s*(\d+)\s*\)?\s+ki jagah ema\s*\(?\s*(\d+)\s*\)?\s+use karo",
            c,
            re.I,
        ) or re.fullmatch(
            r"replace ema\s*\(?\s*(\d+)\s*\)?\s+with ema\s*\(?\s*(\d+)\s*\)?", c, re.I
        )
        sl = re.fullmatch(
            rf"(?:stop loss|sl)\s*({NUM})\s*%\s*(?:karo|rakho)", c, re.I
        ) or re.fullmatch(
            rf"(?:change|set) (?:the )?(?:stop loss|sl) to\s*({NUM})\s*%", c, re.I
        )
        hold = re.fullmatch(
            rf"maximum holding duration\s*({NUM})\s*(minutes?|hours?|days?|bars?|candles?)\s*(?:rakho|karo)",
            c,
            re.I,
        ) or re.fullmatch(
            rf"(?:set |add )?maximum holding duration(?: to)?\s*({NUM})\s*(minutes?|hours?|days?|bars?|candles?)",
            c,
            re.I,
        )
        if ema:
            key = "ema"
            # A unique old period is required; multi-timeframe or multi-use edits need clarification.
            old, new = ema.groups()
            pat = rf"\bema(?:\s*\(\s*{old}\s*\)|\s+{old}\b)"
            if len(re.findall(pat, base, re.I)) != 1 or int(new) < 1:
                return text, error
            base = re.sub(pat, "EMA " + new, base, flags=re.I)
        elif sl:
            key = "sl"
            # Only a single plain initial percentage stop, not trailing/conditional/reference stops.
            pat = rf"(?im)(^|(?<=[.;\n]))(\s*(?:initial )?(?:stop loss|sl)\s*:?[ \t]*)({NUM})(\s*%)(?=\s*(?:[.;\n]|$|(?:aur|and)\s+(?:target|take profit|tp)\b|(?:rakho|karo)\s*(?:[.;\n]|$|(?:aur|and)\s+(?:target|take profit|tp)\b)))"
            matches = list(re.finditer(pat, base))
            if (
                len(matches) != 1
                or len(re.findall(r"\b(?:stop[- ]loss|sl)\b", base, re.I)) != 1
                or float(sl[1]) <= 0
            ):
                return text, error
            m = matches[0]
            base = base[: m.start(3)] + sl[1] + base[m.end(3) :]
        elif hold:
            key = "hold"
            if (
                re.search(r"\b(?:holding|hold|exit after|close after)\b", base, re.I)
                or float(hold[1]) <= 0
            ):
                return text, error
            base = (
                base.rstrip(". ")
                + ". Maximum holding duration "
                + hold[1]
                + " "
                + hold[2]
                + "."
            )
        else:
            return text, error
        if key in used:
            return text, error
        used.add(key)
    return (base, []) if used else (text, error)
