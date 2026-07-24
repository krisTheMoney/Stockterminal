"""Paths and shared configuration."""
import os
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

# The portfolio lives in the repo so the weekly automated report can read it.
PORTFOLIO_FILE = Path(os.environ.get("STOCKTERMINAL_PORTFOLIO", REPO_ROOT / "portfolio.json"))

CACHE_DIR = Path(os.environ.get("STOCKTERMINAL_CACHE", Path.home() / ".cache" / "stockterminal"))
REPORTS_DIR = REPO_ROOT / "reports"

QUOTE_TTL_SECONDS = 5 * 60          # quotes considered fresh for 5 minutes
HISTORY_TTL_SECONDS = 6 * 60 * 60   # daily history refreshed every 6 hours
INFO_TTL_SECONDS = 24 * 60 * 60     # fundamentals refreshed daily

INDICES = [
    ("^GSPC", "S&P 500"),
    ("^DJI", "Dow Jones"),
    ("^IXIC", "Nasdaq"),
    ("^RUT", "Russell 2000"),
    ("^VIX", "VIX"),
    ("^TNX", "10Y Yield"),
]

SECTOR_ETFS = [
    ("XLK", "Technology"),
    ("XLC", "Communication"),
    ("XLY", "Cons. Discretionary"),
    ("XLP", "Cons. Staples"),
    ("XLE", "Energy"),
    ("XLF", "Financials"),
    ("XLV", "Healthcare"),
    ("XLI", "Industrials"),
    ("XLB", "Materials"),
    ("XLRE", "Real Estate"),
    ("XLU", "Utilities"),
]
