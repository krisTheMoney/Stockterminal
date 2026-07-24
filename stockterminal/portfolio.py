"""Portfolio persistence and valuation.

The portfolio is a JSON file (default: portfolio.json in the repo root) so it
can be committed and read by the automated weekly report:

    {
      "cash": 2500.0,
      "holdings": [
        {"ticker": "AAPL", "shares": 10, "cost_basis": 172.35}
      ]
    }

`cost_basis` is the average cost per share. Adding to an existing position
merges shares and recomputes the average cost.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from .config import PORTFOLIO_FILE


@dataclass
class Holding:
    ticker: str
    shares: float
    cost_basis: float

    @property
    def cost_value(self) -> float:
        return self.shares * self.cost_basis


@dataclass
class Portfolio:
    cash: float = 0.0
    holdings: list[Holding] = field(default_factory=list)
    path: Path = PORTFOLIO_FILE

    @classmethod
    def load(cls, path: Path | str | None = None) -> "Portfolio":
        p = Path(path) if path else PORTFOLIO_FILE
        if not p.exists():
            return cls(path=p)
        data = json.loads(p.read_text())
        holdings = [
            Holding(h["ticker"].upper(), float(h["shares"]), float(h["cost_basis"]))
            for h in data.get("holdings", [])
        ]
        return cls(cash=float(data.get("cash", 0.0)), holdings=holdings, path=p)

    def save(self) -> None:
        data = {
            "cash": round(self.cash, 2),
            "holdings": [
                {"ticker": h.ticker, "shares": h.shares, "cost_basis": round(h.cost_basis, 4)}
                for h in sorted(self.holdings, key=lambda h: h.ticker)
            ],
        }
        self.path.write_text(json.dumps(data, indent=2) + "\n")

    def get(self, ticker: str) -> Holding | None:
        ticker = ticker.upper()
        return next((h for h in self.holdings if h.ticker == ticker), None)

    def add(self, ticker: str, shares: float, price: float) -> Holding:
        """Buy `shares` at `price`; merges into an existing position at average cost."""
        if shares <= 0 or price < 0:
            raise ValueError("shares must be > 0 and price >= 0")
        ticker = ticker.upper()
        existing = self.get(ticker)
        if existing:
            total_cost = existing.cost_value + shares * price
            existing.shares += shares
            existing.cost_basis = total_cost / existing.shares
            return existing
        h = Holding(ticker, shares, price)
        self.holdings.append(h)
        return h

    def remove(self, ticker: str, shares: float | None = None) -> Holding:
        """Sell `shares` (or the whole position when omitted). Cost basis is unchanged."""
        existing = self.get(ticker)
        if not existing:
            raise KeyError(f"no position in {ticker.upper()}")
        if shares is None or shares >= existing.shares:
            self.holdings.remove(existing)
        else:
            if shares <= 0:
                raise ValueError("shares must be > 0")
            existing.shares -= shares
        return existing

    def tickers(self) -> list[str]:
        return [h.ticker for h in self.holdings]

    def valuation(self, quotes: dict[str, dict]) -> dict:
        """Combine holdings with quotes into rows plus totals. Missing quotes -> None fields."""
        rows = []
        total_value, total_cost, total_day_change = 0.0, 0.0, 0.0
        priced_all = True
        for h in sorted(self.holdings, key=lambda h: h.ticker):
            q = quotes.get(h.ticker) or {}
            price = q.get("price")
            row = {
                "ticker": h.ticker,
                "shares": h.shares,
                "cost_basis": h.cost_basis,
                "price": price,
                "value": price * h.shares if price else None,
                "gain_pct": (price / h.cost_basis - 1.0) * 100.0 if price and h.cost_basis else None,
                "gain_abs": (price - h.cost_basis) * h.shares if price else None,
                "day_change_pct": q.get("day_change_pct"),
            }
            rows.append(row)
            total_cost += h.cost_value
            if price:
                total_value += row["value"]
                if q.get("prev_close"):
                    total_day_change += (price - q["prev_close"]) * h.shares
            else:
                priced_all = False
        for row in rows:
            row["weight_pct"] = (row["value"] / (total_value + self.cash) * 100.0
                                 if row["value"] and (total_value + self.cash) > 0 else None)
        return {
            "rows": rows,
            "cash": self.cash,
            "total_value": total_value + self.cash,
            "invested_value": total_value,
            "total_cost": total_cost,
            "total_gain_pct": (total_value / total_cost - 1.0) * 100.0 if total_cost and priced_all else None,
            "day_change_abs": total_day_change if priced_all else None,
            "complete": priced_all,
        }
