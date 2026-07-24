"""Pure price-series indicators. No network access — fully testable offline."""
from __future__ import annotations

import numpy as np
import pandas as pd


def sma(close: pd.Series, window: int) -> pd.Series:
    return close.rolling(window, min_periods=window).mean()


def rsi(close: pd.Series, window: int = 14) -> pd.Series:
    """Wilder's RSI."""
    delta = close.diff()
    gain = delta.clip(lower=0.0)
    loss = -delta.clip(upper=0.0)
    avg_gain = gain.ewm(alpha=1 / window, min_periods=window).mean()
    avg_loss = loss.ewm(alpha=1 / window, min_periods=window).mean()
    rs = avg_gain / avg_loss.replace(0.0, np.nan)
    out = 100.0 - 100.0 / (1.0 + rs)
    return out.fillna(100.0).where(close.notna())


def pct_return(close: pd.Series, days: int) -> float:
    """Percent return over the trailing `days` trading days."""
    clean = close.dropna()
    if len(clean) < 2:
        return float("nan")
    days = min(days, len(clean) - 1)
    start, end = clean.iloc[-days - 1], clean.iloc[-1]
    if start == 0 or np.isnan(start) or np.isnan(end):
        return float("nan")
    return (end / start - 1.0) * 100.0


def max_drawdown(close: pd.Series) -> float:
    """Maximum peak-to-trough decline, in percent (negative number)."""
    clean = close.dropna()
    if clean.empty:
        return float("nan")
    running_max = clean.cummax()
    drawdown = clean / running_max - 1.0
    return drawdown.min() * 100.0


def week52_position(close: pd.Series) -> float:
    """Where the last price sits in the trailing 52-week range: 0 = at low, 1 = at high."""
    clean = close.dropna().iloc[-252:]
    if clean.empty:
        return float("nan")
    lo, hi = clean.min(), clean.max()
    if hi == lo:
        return 0.5
    return float((clean.iloc[-1] - lo) / (hi - lo))


def snapshot(close: pd.Series, volume: pd.Series | None = None) -> dict:
    """Compute the standard metric set for one ticker from ~1y of daily closes."""
    clean = close.dropna()
    if clean.empty:
        return {}
    price = float(clean.iloc[-1])
    sma50 = sma(clean, 50).iloc[-1]
    sma200 = sma(clean, 200).iloc[-1]
    metrics = {
        "price": price,
        "rsi": float(rsi(clean).iloc[-1]),
        "sma50": float(sma50) if pd.notna(sma50) else float("nan"),
        "sma200": float(sma200) if pd.notna(sma200) else float("nan"),
        "ret_1w": pct_return(clean, 5),
        "ret_1m": pct_return(clean, 21),
        "ret_3m": pct_return(clean, 63),
        "ret_6m": pct_return(clean, 126),
        "ret_1y": pct_return(clean, 252),
        "wk52_pos": week52_position(clean),
        "max_dd": max_drawdown(clean.iloc[-252:]),
    }
    metrics["above_sma50"] = price > metrics["sma50"] if pd.notna(metrics["sma50"]) else False
    metrics["above_sma200"] = price > metrics["sma200"] if pd.notna(metrics["sma200"]) else False
    if volume is not None:
        vol = volume.dropna().iloc[-21:]
        metrics["avg_dollar_vol"] = float((vol * clean.reindex(vol.index)).mean())
    return metrics
