"""Human-readable titles for generic local drafts, without touching trading rules."""


def professional_title(strategy):
    d = dict(strategy)
    if str(d.get("name", "")).strip().lower() not in {
        "local strategy",
        "local pullback strategy",
        "local crossover strategy",
        "local scheduled strategy",
        "local indicator strategy",
        "local multi-timeframe smc",
    }:
        return d
    m = d["market"]
    side = d.get("direction", "long").upper()
    prefix = f"{m['symbol']} · {m['timeframe']}"
    if d.get("schedule"):
        name = f"{prefix} · {d['schedule']['candle_open_time']} UTC Candle Direction"
    elif d.get("sequence"):
        tfs = list(
            dict.fromkeys(
                x.get("timeframe") or m["timeframe"]
                for x in d.get("indicators", []) + d["sequence"]
            )
        )
        name = f"{m['symbol']} · {' / '.join(tfs)} Structure & Liquidity · {side}"
    else:
        inds = d.get("indicators", [])
        ema = [i for i in inds if i["type"] == "EMA"]
        rsi = [i for i in inds if i["type"] == "RSI"]
        if ema and rsi:
            desc = f"EMA {ema[0]['period']} + RSI {rsi[0]['period']}"
        elif len(ema) >= 2:
            desc = f"EMA {ema[0]['period']}/{ema[1]['period']} Crossover"
        else:
            desc = "Indicator Setup"
        name = f"{prefix} · {desc} · {side}"
    d["name"] = name[:120]
    return d
