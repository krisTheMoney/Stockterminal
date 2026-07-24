"""Rich-based rendering for the terminal."""
from __future__ import annotations

import math

from rich import box
from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

console = Console()

ACTION_STYLES = {"BUY": "bold green", "HOLD": "cyan", "TRIM": "yellow", "SELL": "bold red"}


def _num(x) -> bool:
    return x is not None and not (isinstance(x, float) and math.isnan(x))


def money(x, prefix="$") -> str:
    if not _num(x):
        return "n/a"
    if abs(x) >= 1e12:
        return f"{prefix}{x / 1e12:,.2f}T"
    if abs(x) >= 1e9:
        return f"{prefix}{x / 1e9:,.2f}B"
    return f"{prefix}{x:,.2f}"


def pct(x, plus=True) -> Text:
    if not _num(x):
        return Text("n/a", style="dim")
    sign = "+" if plus else ""
    style = "green" if x > 0 else ("red" if x < 0 else "white")
    return Text(f"{sign if x > 0 else ''}{x:.2f}%", style=style)


def plain(x, fmt="{:.2f}") -> str:
    return fmt.format(x) if _num(x) else "n/a"


def sparkline(values) -> str:
    blocks = "▁▂▃▄▅▆▇█"
    vals = [v for v in values if _num(v)]
    if len(vals) < 2:
        return ""
    lo, hi = min(vals), max(vals)
    if hi == lo:
        return blocks[3] * len(vals)
    return "".join(blocks[int((v - lo) / (hi - lo) * (len(blocks) - 1))] for v in vals)


def indices_table(quotes: list[tuple[str, dict]]) -> Table:
    t = Table(title="US Markets", box=box.SIMPLE_HEAVY, title_style="bold")
    t.add_column("Index")
    t.add_column("Last", justify="right")
    t.add_column("Day", justify="right")
    for label, q in quotes:
        if not q:
            t.add_row(label, "n/a", Text("n/a", style="dim"))
            continue
        t.add_row(label, f"{q['price']:,.2f}", pct(q.get("day_change_pct")))
    return t


def sectors_table(rows: list[tuple[str, dict]]) -> Table:
    t = Table(title="Sectors (ETF proxies)", box=box.SIMPLE_HEAVY, title_style="bold")
    t.add_column("Sector")
    t.add_column("Day", justify="right")
    for label, q in sorted(rows, key=lambda r: -(r[1].get("day_change_pct") or -999)):
        t.add_row(label, pct(q.get("day_change_pct")) if q else Text("n/a", style="dim"))
    return t


def movers_table(gainers: list[dict], losers: list[dict]) -> Table:
    t = Table(title="Movers", box=box.SIMPLE_HEAVY, title_style="bold")
    t.add_column("Gainers")
    t.add_column("%", justify="right")
    t.add_column("Losers")
    t.add_column("%", justify="right")
    for i in range(max(len(gainers), len(losers))):
        g = gainers[i] if i < len(gainers) else {}
        l = losers[i] if i < len(losers) else {}
        t.add_row(
            g.get("ticker", ""), pct(g.get("day_change_pct")),
            l.get("ticker", ""), pct(l.get("day_change_pct")),
        )
    return t


def portfolio_table(valuation: dict) -> Table:
    t = Table(title="Portfolio", box=box.SIMPLE_HEAVY, title_style="bold")
    for col, justify in [("Ticker", "left"), ("Shares", "right"), ("Cost", "right"),
                         ("Price", "right"), ("Value", "right"), ("Day", "right"),
                         ("Gain", "right"), ("Weight", "right")]:
        t.add_column(col, justify=justify)
    for r in valuation["rows"]:
        t.add_row(
            r["ticker"],
            f"{r['shares']:g}",
            f"{r['cost_basis']:,.2f}",
            plain(r["price"], "{:,.2f}"),
            money(r["value"]),
            pct(r["day_change_pct"]),
            pct(r["gain_pct"]),
            plain(r["weight_pct"], "{:.1f}%"),
        )
    t.add_section()
    t.add_row("CASH", "", "", "", money(valuation["cash"]), "", "", "")
    t.add_row(
        Text("TOTAL", style="bold"), "", "", "",
        Text(money(valuation["total_value"]), style="bold"),
        pct(_day_pct(valuation)),
        pct(valuation["total_gain_pct"]),
        "",
    )
    return t


def _day_pct(valuation: dict):
    day = valuation.get("day_change_abs")
    total = valuation.get("invested_value")
    if not _num(day) or not total:
        return None
    prev = total - day
    return day / prev * 100.0 if prev else None


def screener_table(df, title="Screener results") -> Table:
    t = Table(title=title, box=box.SIMPLE_HEAVY, title_style="bold")
    cols = [("Ticker", None), ("Sector", None), ("Price", "price"), ("RSI", "rsi"),
            ("1M", "ret_1m"), ("3M", "ret_3m"), ("1Y", "ret_1y"), ("52w", "wk52_pos"),
            (">200d", "above_sma200")]
    has_fund = "pe" in df.columns
    if has_fund:
        cols += [("P/E", "pe"), ("MktCap", "cap_b"), ("Div", "div_yield")]
    for name, _ in cols:
        t.add_column(name, justify="right" if name not in ("Ticker", "Sector") else "left")
    for ticker, row in df.iterrows():
        cells = [str(ticker), str(row.get("sector", ""))[:18], plain(row.get("price"), "{:,.2f}"),
                 plain(row.get("rsi"), "{:.0f}"), pct(row.get("ret_1m")), pct(row.get("ret_3m")),
                 pct(row.get("ret_1y")), plain(row.get("wk52_pos"), "{:.0%}"),
                 "✓" if row.get("above_sma200") else "✗"]
        if has_fund:
            cells += [plain(row.get("pe"), "{:.1f}"),
                      money(row.get("cap_b") * 1e9 if _num(row.get("cap_b")) else None),
                      plain(row.get("div_yield"), "{:.2f}%")]
        t.add_row(*cells)
    return t


def recommendations_panel(recs) -> Panel:
    body = Table(box=box.SIMPLE, show_header=True, expand=True)
    body.add_column("Ticker", style="bold")
    body.add_column("Action")
    body.add_column("Score", justify="right")
    body.add_column("Why")
    for r in recs:
        body.add_row(
            r.ticker,
            Text(r.action, style=ACTION_STYLES.get(r.action, "white")),
            f"{r.score:+.1f}",
            "; ".join(r.reasons),
        )
    return Panel(body, title="[bold]Recommendations[/bold]",
                 subtitle="rule-based signals — not financial advice", border_style="blue")


def warn(msg: str) -> None:
    console.print(f"[yellow]⚠ {msg}[/yellow]")
