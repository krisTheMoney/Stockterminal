"""Stock screener over the large-cap US universe.

Two stages keep it fast and API-friendly:
1. Price-based metrics (trend, momentum, RSI, 52-week position) computed from
   one batched history download for the whole universe.
2. Fundamentals (P/E, market cap, dividend yield) fetched only for survivors,
   capped at `ENRICH_LIMIT` names.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

from . import data, indicators, universe

ENRICH_LIMIT = 40

PRESETS = {
    "momentum": dict(above_sma200=True, min_ret_3m=5.0, sort="ret_3m"),
    "oversold": dict(max_rsi=35.0, sort="rsi", ascending=True),
    "value": dict(max_pe=18.0, min_cap_b=10.0, sort="pe", ascending=True),
    "dividend": dict(min_div_yield=2.5, min_cap_b=10.0, sort="div_yield"),
    "quality-momentum": dict(above_sma200=True, min_ret_3m=0.0, max_rsi=72.0,
                             min_cap_b=25.0, sort="ret_3m"),
    "breakdown": dict(below_sma200=True, sort="ret_3m", ascending=True),
}


@dataclass
class ScreenCriteria:
    sector: str | None = None
    min_price: float | None = None
    max_price: float | None = None
    min_rsi: float | None = None
    max_rsi: float | None = None
    above_sma200: bool = False
    below_sma200: bool = False
    min_ret_1m: float | None = None
    min_ret_3m: float | None = None
    max_wk52_pos: float | None = None
    min_wk52_pos: float | None = None
    # fundamental filters (applied after enrichment)
    max_pe: float | None = None
    min_cap_b: float | None = None
    min_div_yield: float | None = None
    sort: str = "ret_3m"
    ascending: bool = False
    limit: int = 15
    extra: dict = field(default_factory=dict)

    @classmethod
    def from_preset(cls, name: str, **overrides) -> "ScreenCriteria":
        if name not in PRESETS:
            raise KeyError(f"unknown preset '{name}' (choose from {', '.join(PRESETS)})")
        params = {**PRESETS[name], **overrides}
        return cls(**params)

    @property
    def needs_fundamentals(self) -> bool:
        return any(v is not None for v in (self.max_pe, self.min_cap_b, self.min_div_yield)) \
            or self.sort in ("pe", "cap_b", "div_yield")


def build_metrics(closes: pd.DataFrame, sectors: dict[str, str]) -> pd.DataFrame:
    """One row of indicator metrics per ticker from a frame of close prices."""
    rows = []
    for ticker in closes.columns:
        snap = indicators.snapshot(closes[ticker])
        if not snap:
            continue
        snap["ticker"] = ticker
        snap["sector"] = sectors.get(ticker, "")
        rows.append(snap)
    if not rows:
        return pd.DataFrame()
    return pd.DataFrame(rows).set_index("ticker")


def apply_price_filters(df: pd.DataFrame, c: ScreenCriteria) -> pd.DataFrame:
    if df.empty:
        return df
    mask = pd.Series(True, index=df.index)
    if c.sector:
        mask &= df["sector"].str.contains(c.sector, case=False, na=False)
    if c.min_price is not None:
        mask &= df["price"] >= c.min_price
    if c.max_price is not None:
        mask &= df["price"] <= c.max_price
    if c.min_rsi is not None:
        mask &= df["rsi"] >= c.min_rsi
    if c.max_rsi is not None:
        mask &= df["rsi"] <= c.max_rsi
    if c.above_sma200:
        mask &= df["above_sma200"]
    if c.below_sma200:
        mask &= ~df["above_sma200"].astype(bool)
    if c.min_ret_1m is not None:
        mask &= df["ret_1m"] >= c.min_ret_1m
    if c.min_ret_3m is not None:
        mask &= df["ret_3m"] >= c.min_ret_3m
    if c.max_wk52_pos is not None:
        mask &= df["wk52_pos"] <= c.max_wk52_pos
    if c.min_wk52_pos is not None:
        mask &= df["wk52_pos"] >= c.min_wk52_pos
    return df[mask]


def enrich_fundamentals(df: pd.DataFrame) -> pd.DataFrame:
    """Attach pe / cap_b / div_yield columns via per-ticker info fetches."""
    if df.empty:
        return df
    df = df.copy()
    pe, cap, div = {}, {}, {}
    for ticker in df.index[:ENRICH_LIMIT]:
        info = data.get_info(ticker)
        pe[ticker] = info.get("trailingPE")
        cap[ticker] = (info.get("marketCap") or 0) / 1e9 or None
        d = info.get("dividendYield")
        # yfinance reports dividendYield as a percent in recent versions,
        # as a fraction in older ones — normalize to percent.
        div[ticker] = d * 100.0 if d is not None and d < 0.5 else d
    df["pe"] = pd.Series(pe)
    df["cap_b"] = pd.Series(cap)
    df["div_yield"] = pd.Series(div)
    return df


def apply_fundamental_filters(df: pd.DataFrame, c: ScreenCriteria) -> pd.DataFrame:
    if df.empty:
        return df
    mask = pd.Series(True, index=df.index)
    if c.max_pe is not None:
        mask &= df["pe"].notna() & (df["pe"] > 0) & (df["pe"] <= c.max_pe)
    if c.min_cap_b is not None:
        mask &= df["cap_b"].notna() & (df["cap_b"] >= c.min_cap_b)
    if c.min_div_yield is not None:
        mask &= df["div_yield"].notna() & (df["div_yield"] >= c.min_div_yield)
    return df[mask]


def run(criteria: ScreenCriteria) -> pd.DataFrame:
    """Execute a screen. Returns the result frame (may be empty on network failure)."""
    if not data.network_available():
        return pd.DataFrame()
    sectors = universe.load()
    tickers = universe.tickers(criteria.sector) if criteria.sector else list(sectors)
    closes = data.get_history(tickers, period="1y")
    if closes.empty:
        return pd.DataFrame()
    df = build_metrics(closes, sectors)
    df = apply_price_filters(df, criteria)

    sort_col = criteria.sort
    if criteria.needs_fundamentals:
        # Rank by momentum first so the enrichment cap keeps the most interesting names.
        df = df.sort_values("ret_3m", ascending=False)
        df = enrich_fundamentals(df)
        df = apply_fundamental_filters(df, criteria)
    if sort_col in df.columns:
        df = df.sort_values(sort_col, ascending=criteria.ascending)
    return df.head(criteria.limit)
