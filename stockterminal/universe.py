"""The screener's stock universe: large-cap US stocks grouped by GICS sector.

A snapshot of S&P 500 constituents is bundled so the screener works out of the
box. `refresh()` pulls the current list from Wikipedia when the network allows
and caches it; otherwise the bundled snapshot is used.
"""
from __future__ import annotations

import json
import time

from .config import CACHE_DIR

_UNIVERSE_CACHE = CACHE_DIR / "universe.json"
_UNIVERSE_TTL = 7 * 24 * 3600  # refresh weekly at most

# Bundled snapshot (large-cap US names by GICS sector).
BUNDLED: dict[str, list[str]] = {
    "Technology": [
        "AAPL", "MSFT", "NVDA", "AVGO", "ORCL", "CRM", "ADBE", "AMD", "QCOM", "TXN",
        "INTC", "INTU", "IBM", "NOW", "CSCO", "ACN", "AMAT", "MU", "LRCX", "KLAC",
        "SNPS", "CDNS", "PANW", "CRWD", "FTNT", "ANET", "MSI", "ADI", "NXPI", "MCHP",
        "HPQ", "DELL", "HPE", "STX", "WDC", "ON", "SWKS", "TER", "ZBRA", "KEYS",
        "GLW", "APH", "TEL", "CTSH", "EPAM", "AKAM", "FSLR", "ENPH", "SMCI", "PLTR",
    ],
    "Communication": [
        "GOOGL", "META", "NFLX", "DIS", "CMCSA", "T", "VZ", "TMUS", "CHTR", "WBD",
        "EA", "TTWO", "OMC", "IPG", "LYV", "MTCH", "PINS", "FOXA",
    ],
    "Consumer Discretionary": [
        "AMZN", "TSLA", "HD", "MCD", "NKE", "LOW", "SBUX", "BKNG", "TJX", "ORLY",
        "AZO", "ROST", "MAR", "HLT", "GM", "F", "RCL", "CCL", "NCLH", "EBAY",
        "DECK", "LULU", "YUM", "CMG", "DRI", "DPZ", "ULTA", "BBY", "GPC", "POOL",
        "TSCO", "KMX", "APTV", "LVS", "WYNN", "MGM", "CZR", "EXPE", "ABNB", "DHI",
        "LEN", "PHM", "NVR",
    ],
    "Consumer Staples": [
        "PG", "KO", "PEP", "COST", "WMT", "MDLZ", "PM", "MO", "CL", "KMB",
        "GIS", "K", "HSY", "STZ", "KDP", "MNST", "SYY", "KR", "TGT", "DG",
        "DLTR", "ADM", "TSN", "HRL", "CAG", "SJM", "CPB", "CHD", "CLX", "EL",
        "TAP", "BG", "LW",
    ],
    "Energy": [
        "XOM", "CVX", "COP", "SLB", "EOG", "MPC", "PSX", "VLO", "OXY", "WMB",
        "KMI", "OKE", "HES", "DVN", "FANG", "HAL", "BKR", "TRGP", "APA", "CTRA",
        "EQT",
    ],
    "Financials": [
        "BRK-B", "JPM", "V", "MA", "BAC", "WFC", "GS", "MS", "SCHW", "BLK",
        "C", "AXP", "SPGI", "MCO", "PGR", "CB", "MMC", "AON", "ICE", "CME",
        "COF", "USB", "PNC", "TFC", "BK", "STT", "AIG", "MET", "PRU", "ALL",
        "TRV", "AFL", "HIG", "FITB", "HBAN", "RF", "CFG", "KEY", "MTB", "NTRS",
        "DFS", "SYF", "PYPL", "FIS", "FI", "GPN", "AJG", "BRO", "CINF", "WRB",
        "RJF",
    ],
    "Healthcare": [
        "LLY", "UNH", "JNJ", "ABBV", "MRK", "TMO", "ABT", "DHR", "PFE", "AMGN",
        "ISRG", "SYK", "BSX", "MDT", "GILD", "VRTX", "REGN", "ZTS", "BDX", "HCA",
        "CI", "ELV", "CVS", "HUM", "BIIB", "MRNA", "IDXX", "IQV", "A", "MTD",
        "RMD", "EW", "DXCM", "WAT", "STE", "ZBH", "BAX", "COO", "HOLX", "ALGN",
        "PODD", "INCY", "VTRS", "CNC", "MOH", "UHS", "DVA", "LH", "DGX",
    ],
    "Industrials": [
        "GE", "CAT", "RTX", "HON", "UNP", "BA", "DE", "LMT", "UPS", "ADP",
        "ETN", "ITW", "CSX", "NSC", "WM", "GD", "NOC", "MMM", "PH", "EMR",
        "FDX", "TT", "CARR", "OTIS", "CMI", "PCAR", "JCI", "URI", "PWR", "AME",
        "FAST", "ROK", "DOV", "XYL", "HWM", "IR", "LHX", "TDG", "CPRT", "VRSK",
        "EFX", "GWW", "RSG", "LDOS", "SWK", "MAS", "PNR", "IEX", "TXT", "CHRW",
        "EXPD", "J", "HUBB", "WAB", "DAL", "UAL", "LUV",
    ],
    "Materials": [
        "LIN", "APD", "SHW", "ECL", "FCX", "NEM", "NUE", "DOW", "DD", "PPG",
        "LYB", "VMC", "MLM", "IFF", "ALB", "CF", "MOS", "EMN", "IP", "PKG",
        "AMCR", "BALL", "AVY", "STLD",
    ],
    "Real Estate": [
        "PLD", "AMT", "EQIX", "CCI", "PSA", "O", "SPG", "WELL", "DLR", "AVB",
        "EQR", "VTR", "EXR", "MAA", "ESS", "ARE", "KIM", "REG", "HST", "BXP",
        "UDR", "CPT", "FRT", "IRM", "SBAC", "VICI", "CSGP", "WY",
    ],
    "Utilities": [
        "NEE", "DUK", "SO", "D", "AEP", "SRE", "EXC", "XEL", "ED", "WEC",
        "PEG", "ES", "EIX", "ETR", "DTE", "PPL", "FE", "AEE", "CMS", "CNP",
        "ATO", "NI", "LNT", "EVRG", "AES", "PNW", "NRG", "CEG", "VST", "PCG",
    ],
}


def sectors() -> list[str]:
    return list(BUNDLED.keys())


def load() -> dict[str, str]:
    """Return {ticker: sector}, preferring a fresh cached copy from Wikipedia."""
    if _UNIVERSE_CACHE.exists() and time.time() - _UNIVERSE_CACHE.stat().st_mtime < _UNIVERSE_TTL:
        try:
            return json.loads(_UNIVERSE_CACHE.read_text())
        except (json.JSONDecodeError, OSError):
            pass
    return {t: sector for sector, tickers in BUNDLED.items() for t in tickers}


def refresh() -> tuple[dict[str, str], str]:
    """Fetch the current S&P 500 list from Wikipedia. Returns (universe, source)."""
    import pandas as pd

    try:
        tables = pd.read_html("https://en.wikipedia.org/wiki/List_of_S%26P_500_companies")
        df = tables[0]
        universe = {
            str(row["Symbol"]).replace(".", "-"): str(row["GICS Sector"])
            for _, row in df.iterrows()
        }
        if len(universe) < 400:
            raise ValueError(f"only {len(universe)} rows parsed")
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        _UNIVERSE_CACHE.write_text(json.dumps(universe, indent=0))
        return universe, "wikipedia"
    except Exception:
        return load(), "bundled"


def tickers(sector: str | None = None) -> list[str]:
    uni = load()
    if sector:
        want = sector.lower()
        return [t for t, s in uni.items() if want in s.lower()]
    return list(uni.keys())
