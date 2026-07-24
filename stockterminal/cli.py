"""Command-line interface for Stockterminal.

    stock market [--watch]        live dashboard: indices, sectors, movers
    stock quote AAPL MSFT ...     quick quotes with key stats
    stock chart AAPL              1-year sparkline chart
    stock screen [...filters]     stock screener (or --preset momentum|value|...)
    stock portfolio [show]        portfolio table
    stock portfolio add T N P     buy N shares of T at price P
    stock portfolio remove T [N]  sell N shares (all if omitted)
    stock portfolio cash AMOUNT   set cash balance
    stock analyze                 BUY/HOLD/TRIM/SELL tips for your holdings
    stock report                  write the weekly markdown report
    stock universe refresh        update the S&P 500 list from Wikipedia
"""
from __future__ import annotations

import argparse
import sys
import time

from . import __version__, data, report, screener, universe
from .analysis import order, recommend
from .config import INDICES, SECTOR_ETFS
from .portfolio import Portfolio
from .report import holding_metrics
from . import ui


def cmd_market(args) -> None:
    def render() -> None:
        idx = [(label, data.get_quote(sym)) for sym, label in INDICES]
        sec = [(label, data.get_quote(sym)) for sym, label in SECTOR_ETFS]
        gainers, losers = data.get_movers()
        ui.console.print(ui.indices_table(idx))
        ui.console.print(ui.sectors_table(sec))
        if gainers or losers:
            ui.console.print(ui.movers_table(gainers, losers))
        if not any(q for _, q in idx):
            ui.warn("no market data — check your network connection")

    if args.watch:
        try:
            while True:
                ui.console.clear()
                ui.console.print(f"[dim]{time.strftime('%Y-%m-%d %H:%M:%S')} — refreshing every "
                                 f"{args.interval}s, Ctrl-C to stop[/dim]")
                render()
                time.sleep(args.interval)
        except KeyboardInterrupt:
            return
    else:
        render()


def cmd_quote(args) -> None:
    for ticker in args.tickers:
        t = ticker.upper()
        q = data.get_quote(t)
        if not q:
            ui.warn(f"{t}: no data")
            continue
        info = data.get_info(t)
        name = info.get("shortName") or t
        line = (f"[bold]{t}[/bold] {name} — ${q['price']:,.2f} ")
        ui.console.print(line, ui.pct(q.get("day_change_pct")))
        details = []
        if q.get("market_cap"):
            details.append(f"cap {ui.money(q['market_cap'])}")
        if info.get("trailingPE"):
            details.append(f"P/E {info['trailingPE']:.1f}")
        if q.get("year_low") and q.get("year_high"):
            details.append(f"52w {q['year_low']:,.2f}–{q['year_high']:,.2f}")
        if q.get("sma200"):
            trend = "above" if q["price"] > q["sma200"] else "below"
            details.append(f"{trend} 200d avg")
        if details:
            ui.console.print("  [dim]" + " · ".join(details) + "[/dim]")


def cmd_chart(args) -> None:
    t = args.ticker.upper()
    closes = data.get_history([t], period=args.period)
    if closes.empty or t not in closes.columns:
        ui.warn(f"{t}: no history available")
        return
    s = closes[t].dropna()
    step = max(1, len(s) // 60)
    ui.console.print(f"[bold]{t}[/bold] {args.period} — "
                     f"{s.iloc[0]:,.2f} → {s.iloc[-1]:,.2f} ", ui.pct((s.iloc[-1] / s.iloc[0] - 1) * 100))
    ui.console.print(ui.sparkline(list(s[::step])))


def cmd_screen(args) -> None:
    if args.preset:
        criteria = screener.ScreenCriteria.from_preset(args.preset, limit=args.limit)
        title = f"Screener — preset: {args.preset}"
    else:
        criteria = screener.ScreenCriteria(
            sector=args.sector, min_price=args.min_price, max_price=args.max_price,
            min_rsi=args.min_rsi, max_rsi=args.max_rsi,
            above_sma200=args.above_sma200, below_sma200=args.below_sma200,
            min_ret_1m=args.min_ret_1m, min_ret_3m=args.min_ret_3m,
            max_pe=args.max_pe, min_cap_b=args.min_cap, min_div_yield=args.min_div,
            sort=args.sort, ascending=args.asc, limit=args.limit,
        )
        title = "Screener results"
    with ui.console.status("screening..."):
        df = screener.run(criteria)
    if df.empty:
        ui.warn("no matches (or market data unavailable)")
        return
    ui.console.print(ui.screener_table(df, title))


def cmd_portfolio(args) -> None:
    pf = Portfolio.load(args.file)
    action = args.pf_action or "show"
    if action == "add":
        h = pf.add(args.ticker, args.shares, args.price)
        pf.save()
        ui.console.print(f"added — now {h.shares:g} {h.ticker} @ avg cost {h.cost_basis:,.2f}")
    elif action == "remove":
        h = pf.remove(args.ticker, args.shares)
        pf.save()
        ui.console.print(f"removed {args.shares or 'all'} {h.ticker}")
    elif action == "cash":
        pf.cash = args.amount
        pf.save()
        ui.console.print(f"cash set to ${pf.cash:,.2f}")
    else:
        if not pf.holdings and not pf.cash:
            ui.warn(f"portfolio is empty — add holdings with: "
                    f"python -m stockterminal portfolio add TICKER SHARES PRICE")
            return
        with ui.console.status("fetching quotes..."):
            quotes = data.get_quotes(pf.tickers())
        valuation = pf.valuation(quotes)
        ui.console.print(ui.portfolio_table(valuation))
        if not valuation["complete"]:
            ui.warn("some quotes unavailable — totals are incomplete")


def cmd_analyze(args) -> None:
    pf = Portfolio.load(args.file)
    if not pf.holdings:
        ui.warn("portfolio is empty — nothing to analyze")
        return
    with ui.console.status("fetching data and scoring..."):
        quotes = data.get_quotes(pf.tickers())
        valuation = pf.valuation(quotes)
        closes = data.get_history(pf.tickers(), period="1y")
        if closes.empty:
            ui.warn("market data unavailable — cannot analyze")
            return
        recs = order([recommend(m) for m in holding_metrics(pf, closes, valuation)])
    ui.console.print(ui.recommendations_panel(recs))


def cmd_report(args) -> None:
    pf = Portfolio.load(args.file)
    with ui.console.status("building weekly report..."):
        path = report.write(pf)
    ui.console.print(f"report written to [bold]{path}[/bold]")
    if args.show:
        ui.console.print(open(path).read())


def cmd_universe(args) -> None:
    if args.uni_action == "refresh":
        uni, source = universe.refresh()
        ui.console.print(f"universe: {len(uni)} tickers (source: {source})")
    else:
        uni = universe.load()
        ui.console.print(f"{len(uni)} tickers across {len(set(uni.values()))} sectors")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="stockterminal",
                                description="Terminal for analyzing US stocks and your portfolio")
    p.add_argument("--version", action="version", version=f"stockterminal {__version__}")
    sub = p.add_subparsers(dest="command")

    m = sub.add_parser("market", help="live market dashboard")
    m.add_argument("--watch", action="store_true", help="auto-refresh")
    m.add_argument("--interval", type=int, default=30, help="refresh seconds (default 30)")
    m.set_defaults(func=cmd_market)

    q = sub.add_parser("quote", help="quick quotes")
    q.add_argument("tickers", nargs="+")
    q.set_defaults(func=cmd_quote)

    c = sub.add_parser("chart", help="price sparkline")
    c.add_argument("ticker")
    c.add_argument("--period", default="1y", help="e.g. 3mo, 6mo, 1y, 5y")
    c.set_defaults(func=cmd_chart)

    s = sub.add_parser("screen", help="stock screener")
    s.add_argument("--preset", choices=sorted(screener.PRESETS), help="predefined screen")
    s.add_argument("--sector", help=f"one of: {', '.join(universe.sectors())}")
    s.add_argument("--min-price", type=float)
    s.add_argument("--max-price", type=float)
    s.add_argument("--min-rsi", type=float)
    s.add_argument("--max-rsi", type=float)
    s.add_argument("--above-sma200", action="store_true", help="price above 200-day average")
    s.add_argument("--below-sma200", action="store_true")
    s.add_argument("--min-ret-1m", type=float, help="minimum 1-month %% return")
    s.add_argument("--min-ret-3m", type=float)
    s.add_argument("--max-pe", type=float)
    s.add_argument("--min-cap", type=float, help="minimum market cap in $B")
    s.add_argument("--min-div", type=float, help="minimum dividend yield %%")
    s.add_argument("--sort", default="ret_3m",
                   help="rsi|ret_1m|ret_3m|ret_1y|wk52_pos|pe|cap_b|div_yield")
    s.add_argument("--asc", action="store_true", help="sort ascending")
    s.add_argument("--limit", type=int, default=15)
    s.set_defaults(func=cmd_screen)

    pf = sub.add_parser("portfolio", help="view and edit your portfolio")
    pf.add_argument("--file", help="portfolio JSON path (default: repo portfolio.json)")
    pfsub = pf.add_subparsers(dest="pf_action")
    pfsub.add_parser("show", help="portfolio table")
    a = pfsub.add_parser("add", help="buy shares")
    a.add_argument("ticker")
    a.add_argument("shares", type=float)
    a.add_argument("price", type=float)
    r = pfsub.add_parser("remove", help="sell shares")
    r.add_argument("ticker")
    r.add_argument("shares", type=float, nargs="?")
    cash = pfsub.add_parser("cash", help="set cash balance")
    cash.add_argument("amount", type=float)
    pf.set_defaults(func=cmd_portfolio)

    an = sub.add_parser("analyze", help="BUY/HOLD/TRIM/SELL tips for your holdings")
    an.add_argument("--file", help="portfolio JSON path")
    an.set_defaults(func=cmd_analyze)

    rp = sub.add_parser("report", help="write the weekly markdown report")
    rp.add_argument("--file", help="portfolio JSON path")
    rp.add_argument("--show", action="store_true", help="print the report")
    rp.set_defaults(func=cmd_report)

    u = sub.add_parser("universe", help="screener stock universe")
    usub = u.add_subparsers(dest="uni_action")
    usub.add_parser("refresh", help="refresh S&P 500 list from Wikipedia")
    u.set_defaults(func=cmd_universe)

    return p


def main(argv: list[str] | None = None) -> None:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "command", None):
        parser.print_help()
        sys.exit(0)
    try:
        args.func(args)
    except (KeyError, ValueError) as e:
        ui.warn(str(e))
        sys.exit(1)
