"""Closed grammar for the full two-sided EMA review template."""

import re
from .schemas import Strategy
from .schedule_days import clause_days
from .strategy_titles import professional_title


def parse_structured_ema(text):
    raw = (
        text.lower()
        .replace("**", "")
        .replace("’", "'")
        .replace("–", "-")
        .replace("`", "")
    )
    lines = [
        re.sub(r"\s+", " ", x.strip().lstrip("- ")).rstrip(".")
        for x in raw.splitlines()
        if x.strip()
    ]
    if lines and re.fullmatch(
        r"### [a-z0-9]+usdt - ema \d+ & ema \d+ crossover strategy", lines[0]
    ):
        lines.pop(0)
    headings = {
        "market & timeframe",
        "long entry",
        "short entry",
        "stop loss",
        "take profit",
        "execution rules",
    }
    lines = [x for x in lines if x not in headings]
    if len(lines) != 19:
        return None
    market = re.fullmatch(
        r"trade ([a-z0-9]+usdt) on the (1|5|15|30)-minute timeframe", lines[0]
    )
    ema = re.fullmatch(
        r"use ema (\d+) and ema (\d+) calculated on candle closing prices", lines[2]
    )
    if not market or not ema or lines[1] != "allow both long and short trades":
        return None
    fast, slow = map(int, ema.groups())
    if not (2 <= fast < slow <= 500):
        return None
    expected = [
        f"ema {fast} crosses above ema {slow}",
        "wait for the signal candle to fully close",
        "enter long at the next candle's open",
        f"ema {fast} crosses below ema {slow}",
        "wait for the signal candle to fully close",
        "enter short at the next candle's open",
    ]
    if lines[3:9] != expected:
        return None
    lo = re.fullmatch(
        r"long: (\d+(?:\.\d+)?) (usdt|%) below the signal candle(?:'s)? low", lines[9]
    )
    hi = re.fullmatch(
        r"short: (\d+(?:\.\d+)?) (usdt|%) above the signal candle(?:'s)? high",
        lines[10],
    )
    rr = re.fullmatch(r"fixed risk-to-reward ratio of 1:(\d+(?:\.\d+)?)", lines[11])
    be = re.fullmatch(r"1:(\d+(?:\.\d+)?) k(?:e)? baad breakeven", lines[12])
    if not lo or not hi or lo.groups() != hi.groups() or not rr or not be:
        return None
    if lines[13:17] != [
        "only one open position at any time",
        "ignore new signals while a position is open",
        "use confirmed candles only",
        "no additional indicators or discretionary filters",
    ]:
        return None
    if lines[17] != "do not use future candle information":
        return None
    days = clause_days(lines[18])
    if not days:
        return None
    group = lambda op: {
        "mode": "all",
        "conditions": [{"left": "fast", "operator": op, "right": "slow"}],
    }
    stop = {
        "type": "signal_candle",
        "buffer_price_distance" if lo[2] == "usdt" else "buffer_percent": float(lo[1]),
    }
    d = {
        "name": "EMA crossover",
        "market": {"symbol": market[1].upper(), "timeframe": market[2] + "m"},
        "direction": "both",
        "indicators": [
            {"id": "fast", "type": "EMA", "period": fast},
            {"id": "slow", "type": "EMA", "period": slow},
        ],
        "entries": {"long": group("crosses_above"), "short": group("crosses_below")},
        "allowed_weekdays": list(days),
        "risk": {
            "stop_loss": stop,
            "take_profit": {"type": "risk_reward", "value": float(rr[1])},
            "exit_management": {
                "breakeven": {"trigger_r": float(be[1]), "trigger_mode": "touch"}
            },
        },
    }
    return professional_title(Strategy.model_validate(d).model_dump(mode="json"))
