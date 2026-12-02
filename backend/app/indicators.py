"""Causal indicators; all warm-up values remain NaN."""

import numpy as np
import pandas as pd
from .schemas import Strategy


def wilder(series, n):
    a = np.asarray(series, dtype=float)
    out = np.full(len(a), np.nan)
    valid = np.flatnonzero(np.isfinite(a))
    if len(valid) < n:
        return pd.Series(out, index=series.index)
    i = valid[n - 1]
    out[i] = a[valid[:n]].mean()
    for j in range(i + 1, len(a)):
        if np.isfinite(a[j]):
            out[j] = (out[j - 1] * (n - 1) + a[j]) / n
    return pd.Series(out, index=series.index)


def features(df, strategy: Strategy):
    close = df.close
    high = df.high
    low = df.low
    tr = pd.concat(
        [high - low, (high - close.shift()).abs(), (low - close.shift()).abs()], axis=1
    ).max(axis=1)
    out = {k: df[k].to_numpy(float) for k in ("open", "high", "low", "close", "volume")}
    for x in strategy.indicators:
        n = x.period
        if x.type == "EMA":
            v = close.ewm(span=n, adjust=False, min_periods=n).mean()
        elif x.type == "SMA":
            v = close.rolling(n).mean()
        elif x.type == "ATR":
            v = wilder(tr, n)
        elif x.type == "RSI":
            delta = close.diff()
            up = wilder(delta.clip(lower=0), n)
            down = wilder(-delta.clip(upper=0), n)
            v = 100 - 100 / (1 + up / down)
            v = v.mask((up == 0) & (down == 0), 50)
        elif x.type == "ADX":
            u = high.diff()
            d = -low.diff()
            plus = u.where((u > d) & (u > 0), 0)
            minus = d.where((d > u) & (d > 0), 0)
            atr = wilder(tr, n)
            p = 100 * wilder(plus, n) / atr
            m = 100 * wilder(minus, n) / atr
            dx = (100 * (p - m).abs() / (p + m)).mask((p + m) == 0, 0)
            v = wilder(dx, n)
        elif x.type == "MACD":
            v = (
                close.ewm(span=x.fast, adjust=False, min_periods=x.fast).mean()
                - close.ewm(span=x.slow, adjust=False, min_periods=x.slow).mean()
            )
            sig = v.ewm(span=x.signal, adjust=False, min_periods=x.signal).mean()
            out[x.id + ".signal"] = sig.to_numpy()
            out[x.id + ".histogram"] = (v - sig).to_numpy()
        elif x.type == "BOLLINGER_BANDS":
            v = close.rolling(n).mean()
            sigma = close.rolling(n).std(ddof=0)
            out[x.id + ".upper"] = (v + x.stddev * sigma).to_numpy(float)
            out[x.id + ".lower"] = (v - x.stddev * sigma).to_numpy(float)
        elif x.type == "DONCHIAN":
            upper = high.rolling(n).max()
            lower = low.rolling(n).min()
            v = (upper + lower) / 2
            out[x.id + ".upper"] = upper.to_numpy(float)
            out[x.id + ".lower"] = lower.to_numpy(float)
        elif x.type == "VWAP":
            # UTC session VWAP using bar typical price and base asset volume.
            day = df.timestamp.astype("int64") // 86400000
            volume = df.volume
            total = volume.groupby(day).cumsum()
            v = ((high + low + close) / 3 * volume).groupby(day).cumsum() / total.where(
                total > 0
            )
            if len(df) and df.timestamp.iloc[0] % 86400000:
                v = v.mask(day == day.iloc[0])
        elif x.type == "STOCH_RSI":
            delta = close.diff()
            up = wilder(delta.clip(lower=0), n)
            down = wilder(-delta.clip(upper=0), n)
            rsi = (100 - 100 / (1 + up / down)).mask((up == 0) & (down == 0), 50)
            lo = rsi.rolling(x.stochastic_period).min()
            hi = rsi.rolling(x.stochastic_period).max()
            raw = 100 * (rsi - lo) / (hi - lo).where(hi > lo)
            k = raw.rolling(x.smooth_k).mean()
            d = k.rolling(x.smooth_d).mean()
            v = k
            out[x.id + ".k"] = k.to_numpy(float)
            out[x.id + ".d"] = d.to_numpy(float)
        elif x.type == "SUPERTREND":
            v, direction = supertrend(high, low, close, wilder(tr, n), x.multiplier)
            out[x.id + ".direction"] = direction
        else:
            raise ValueError("unsupported indicator " + x.type)
        out[x.id] = v.to_numpy(float)
    return out


def supertrend(high, low, close, atr, multiplier):
    """Wilder ATR bands, initial downtrend, flip only on close beyond the current finalized band."""
    mid = (np.asarray(high) + np.asarray(low)) / 2
    a = np.asarray(atr)
    c = np.asarray(close)
    upper = mid + multiplier * a
    lower = mid - multiplier * a
    value = np.full(len(c), np.nan)
    direction = np.full(len(c), np.nan)
    for i in range(len(c)):
        if not np.isfinite(a[i]):
            continue
        if i == 0 or not np.isfinite(direction[i - 1]):
            direction[i] = -1
            value[i] = upper[i]
            continue
        if not (upper[i] < upper[i - 1] or c[i - 1] > upper[i - 1]):
            upper[i] = upper[i - 1]
        if not (lower[i] > lower[i - 1] or c[i - 1] < lower[i - 1]):
            lower[i] = lower[i - 1]
        direction[i] = (
            1 if (c[i] > upper[i] if direction[i - 1] < 0 else c[i] >= lower[i]) else -1
        )
        value[i] = lower[i] if direction[i] > 0 else upper[i]
    return pd.Series(value, index=close.index), direction
