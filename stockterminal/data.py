"""Market data access via yfinance, with a light on-disk cache.

Every fetch is wrapped so network failures degrade to empty results instead of
crashing the terminal — callers render "n/a" for anything missing.
"""
from __future__ import annotations

import json
import logging
import time
import warnings
from pathlib import Path

import pandas as pd

from .config import CACHE_DIR, HISTORY_TTL_SECONDS, INFO_TTL_SECONDS, QUOTE_TTL_SECONDS

warnings.filterwarnings("ignore", category=FutureWarning)
logging.getLogger("yfinance").setLevel(logging.CRITICAL)

_INFO_KEYS = [
    "shortName", "sector", "industry", "marketCap", "trailingPE", "forwardPE",
    "dividendYield", "targetMeanPrice", "recommendationKey", "beta",
    "profitMargins", "revenueGrowth", "totalCash", "totalDebt",
]


def _cache_path(kind: str, key: str) -> Path:
    safe = key.replace("^", "_IDX_").replace("/", "_")
    d = CACHE_DIR / kind
    d.mkdir(parents=True, exist_ok=True)
    return d / f"{safe}.json"


def _cache_get(kind: str, key: str, ttl: int):
    p = _cache_path(kind, key)
    if p.exists() and time.time() - p.stat().st_mtime < ttl:
        try:
            return json.loads(p.read_text())
        except (json.JSONDecodeError, OSError):
            return None
    return None


def _cache_put(kind: str, key: str, value) -> None:
    try:
        _cache_path(kind, key).write_text(json.dumps(value))
    except OSError:
        pass


_network_ok: bool | None = None


def network_available() -> bool:
    """One cheap probe per process — lets expensive bulk fetches fail fast offline."""
    global _network_ok
    if _network_ok is None:
        _network_ok = bool(get_quote("^GSPC"))
    return _network_ok


def get_quote(ticker: str) -> dict:
    """Return {price, prev_close, day_change_pct, ...} or {} on failure."""
    cached = _cache_get("quote", ticker, QUOTE_TTL_SECONDS)
    if cached is not None:
        return cached
    try:
        import yfinance as yf

        fi = yf.Ticker(ticker).fast_info
        price = fi.last_price
        prev = fi.previous_close
        quote = {
            "ticker": ticker,
            "price": float(price),
            "prev_close": float(prev) if prev else None,
            "day_change_pct": (price / prev - 1.0) * 100.0 if prev else None,
            "market_cap": getattr(fi, "market_cap", None),
            "year_high": getattr(fi, "year_high", None),
            "year_low": getattr(fi, "year_low", None),
            "sma50": getattr(fi, "fifty_day_average", None),
            "sma200": getattr(fi, "two_hundred_day_average", None),
        }
        _cache_put("quote", ticker, quote)
        return quote
    except Exception:
        return {}


def get_quotes(tickers: list[str]) -> dict[str, dict]:
    return {t: q for t in tickers if (q := get_quote(t))}


def get_history(tickers: list[str], period: str = "1y") -> pd.DataFrame:
    """Daily close prices, one column per ticker. Empty DataFrame on failure."""
    key = f"{'_'.join(sorted(tickers))[:180]}__{period}"
    cache_file = CACHE_DIR / "history" / f"{abs(hash(key))}.parquet"
    if cache_file.exists() and time.time() - cache_file.stat().st_mtime < HISTORY_TTL_SECONDS:
        try:
            return pd.read_parquet(cache_file)
        except Exception:
            pass
    try:
        import yfinance as yf

        raw = yf.download(tickers, period=period, interval="1d", auto_adjust=True,
                          progress=False, group_by="column", threads=True)
        if raw is None or raw.empty:
            return pd.DataFrame()
        closes = raw["Close"] if isinstance(raw.columns, pd.MultiIndex) else raw[["Close"]].rename(columns={"Close": tickers[0]})
        closes = closes.dropna(how="all")
        try:
            cache_file.parent.mkdir(parents=True, exist_ok=True)
            closes.to_parquet(cache_file)
        except Exception:
            pass
        return closes
    except Exception:
        return pd.DataFrame()


def get_history_with_volume(tickers: list[str], period: str = "1y") -> tuple[pd.DataFrame, pd.DataFrame]:
    """(closes, volumes) frames; empty frames on failure."""
    try:
        import yfinance as yf

        raw = yf.download(tickers, period=period, interval="1d", auto_adjust=True,
                          progress=False, group_by="column", threads=True)
        if raw is None or raw.empty:
            return pd.DataFrame(), pd.DataFrame()
        if isinstance(raw.columns, pd.MultiIndex):
            return raw["Close"].dropna(how="all"), raw["Volume"].dropna(how="all")
        return (raw[["Close"]].rename(columns={"Close": tickers[0]}),
                raw[["Volume"]].rename(columns={"Volume": tickers[0]}))
    except Exception:
        return pd.DataFrame(), pd.DataFrame()


def get_info(ticker: str) -> dict:
    """Fundamentals subset for one ticker; {} on failure."""
    cached = _cache_get("info", ticker, INFO_TTL_SECONDS)
    if cached is not None:
        return cached
    try:
        import yfinance as yf

        raw = yf.Ticker(ticker).get_info()
        info = {k: raw.get(k) for k in _INFO_KEYS}
        _cache_put("info", ticker, info)
        return info
    except Exception:
        return {}


def get_movers() -> tuple[list[dict], list[dict]]:
    """(gainers, losers) from Yahoo's predefined screeners; ([], []) on failure."""
    def _run(name: str) -> list[dict]:
        try:
            import yfinance as yf

            res = yf.screen(name, count=8)
            return [
                {
                    "ticker": q.get("symbol"),
                    "name": (q.get("shortName") or "")[:28],
                    "price": q.get("regularMarketPrice"),
                    "day_change_pct": q.get("regularMarketChangePercent"),
                }
                for q in res.get("quotes", [])
            ]
        except Exception:
            return []

    return _run("day_gainers"), _run("day_losers")
