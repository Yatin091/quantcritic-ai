"""Conservative normalization of common Hinglish clauses; no guessing missing rules."""

import re


def normalize_user_language(text):
    # Fully matched Hinglish crossover grammar; every original clause is represented.
    compact = " ".join(text.strip().split())
    m = re.fullmatch(
        r"([a-z0-9]{3,20}usdt) (1|5|15|30|60|240) minute timeframe par EMA (\d+) crosses (above|below) EMA (\d+) hone par (BUY|SELL) karo\. Stop loss (\d+(?:\.\d+)?)% aur target (\d+(?:\.\d+)?)R rakho\. Risk (\d+(?:\.\d+)?) USDT\. No leverage\. Entry next candle open par lo\.(?: Maximum holding duration (\d+(?:\.\d+)?) (minutes?|hours?|days?|bars?|candles?)\.)?",
        compact,
        re.I,
    )
    if m:
        sym, tf, fast, cross, slow, side, sl, rr, risk, hold, unit = m.groups()
        tf = {"60": "1h", "240": "4h"}.get(tf, tf + "m")
        return (
            f"Trade {sym.upper()} on {tf}. {'LONG' if side.upper() == 'BUY' else 'SHORT'} only. EMA({fast}) crosses {cross.lower()} EMA({slow}). Stop loss {sl}%. Target {rr}R. Account risk {risk} USDT. No leverage. Next candle open."
            + (f" Maximum holding duration {hold} {unit}." if hold else "")
        )
    # Only exact complete clauses. Unknown words remain for the provider.
    patterns = [
        (
            r"([a-z0-9]{3,20}usdt) (?:ko )?(1m|5m|15m|30m|1h|4h|1d) (?:par|pe) backtest karo",
            r"Backtest \1 on \2",
        ),
        (r"sirf (long|short)(?: trade)?(?: lo| karo)?", r"\1 only"),
        (
            r"candle ema\((\d+)\) ke (upar|neeche) close (?:ho|kare)",
            lambda m: f"Close {'above' if m[2] == 'upar' else 'below'} EMA({m[1]})",
        ),
        (
            r"rsi\((\d+)\) (\d+(?:\.\d+)?) ko (upar|neeche) cross kare",
            lambda m: (
                f"RSI({m[1]}) crosses {'above' if m[3] == 'upar' else 'below'} {m[2]}"
            ),
        ),
        (r"roz (\d{2}:\d{2}) utc ki candle", r"Daily UTC candle at \1"),
        (
            r"hari candle (?:par )?long,? laal candle (?:par )?short,? doji skip",
            r"Bullish long, bearish short, doji skip",
        ),
        (r"sl (\d+(?:\.\d+)?)(%| ticks) (?:rakho|ho)", r"Stop loss \1\2"),
        (r"tp (\d+(?:\.\d+)?)(%| ticks|r) (?:rakho|ho)", r"Take profit \1\2"),
        (r"account (?:ka )?(\d+(?:\.\d+)?)% risk(?: rakho)?", r"Account risk \1%"),
        (r"leverage (?:mat lo|nahi|nhi)", r"No leverage"),
        (r"agli candle (?:ke )?open (?:par|pe) entry (?:lo|karo)", r"Next candle open"),
        (r"ek din me ek hi trade utc", r"One trade per UTC day"),
        (r"ek hi position open(?: rakho)?", r"One open position"),
    ]
    parts = re.split(r"((?<!\d)\.|\.(?!\d)|[;\n]+)", text)
    for i in range(0, len(parts), 2):
        c = parts[i].strip()
        for pattern, replacement in patterns:
            if re.fullmatch(pattern, c, re.I):
                parts[i] = re.sub(pattern, replacement, c, flags=re.I)
                break
    return "".join(parts)
