"""Stockterminal web dashboard.

Run locally:  streamlit run streamlit_app.py
Deploys as-is on Streamlit Community Cloud (entrypoint: streamlit_app.py).

Reuses the same engine as the CLI (stockterminal.*): data layer, screener,
portfolio, recommendation engine, and weekly report.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent))

st.set_page_config(page_title="Stockterminal", page_icon="📈", layout="wide")

from stockterminal import data, report, screener, universe  # noqa: E402
from stockterminal.analysis import order, recommend  # noqa: E402
from stockterminal.config import INDICES, SECTOR_ETFS  # noqa: E402
from stockterminal.portfolio import Portfolio  # noqa: E402
from stockterminal.report import holding_metrics  # noqa: E402

ACCENT = "#2a78d6"   # categorical slot 1 (light surface)
GREEN = "#008300"    # gains
RED = "#e34948"      # losses
BADGE = {"BUY": "🟢", "HOLD": "🔵", "TRIM": "🟡", "SELL": "🔴"}

NETWORK_HINT = ("Market data unavailable — Yahoo Finance may be unreachable from "
                "this network. Portfolio bookkeeping still works; prices show as n/a.")


# --- cached data wrappers -------------------------------------------------

@st.cache_data(ttl=300, show_spinner=False)
def quote_for(ticker: str) -> dict:
    return data.get_quote(ticker)


@st.cache_data(ttl=300, show_spinner=False)
def quotes_for(tickers: tuple[str, ...]) -> dict:
    return data.get_quotes(list(tickers))


@st.cache_data(ttl=3600, show_spinner=False)
def history_for(tickers: tuple[str, ...], period: str = "1y") -> pd.DataFrame:
    return data.get_history(list(tickers), period)


@st.cache_data(ttl=300, show_spinner=False)
def movers() -> tuple[list[dict], list[dict]]:
    return data.get_movers()


def clear_caches() -> None:
    quote_for.clear()
    quotes_for.clear()
    history_for.clear()


# --- formatting helpers ---------------------------------------------------

def fmt_pct(x) -> str:
    if x is None or (isinstance(x, float) and x != x):
        return "n/a"
    return f"{x:+.2f}%"


def fmt_num(x, fmt="{:,.2f}") -> str:
    if x is None or (isinstance(x, float) and x != x):
        return "n/a"
    return fmt.format(x)


def color_signed(v) -> str:
    if v is None or (isinstance(v, float) and v != v):
        return ""
    return f"color: {GREEN}" if v > 0 else (f"color: {RED}" if v < 0 else "")


def signed_table(df: pd.DataFrame, signed_cols: list[str], formats: dict):
    """st.dataframe with green/red signed columns; signs stay in the text so
    color is never the only encoding."""
    present = [c for c in signed_cols if c in df.columns]
    styler = df.style.map(color_signed, subset=present).format(formats, na_rep="n/a")
    st.dataframe(styler, hide_index=True, width="stretch")


# --- pages ----------------------------------------------------------------

def page_market() -> None:
    st.subheader("US markets")
    cols = st.columns(len(INDICES))
    got_any = False
    for col, (sym, label) in zip(cols, INDICES):
        q = quote_for(sym)
        if q:
            got_any = True
            delta = q.get("day_change_pct")
            val = f"{q['price']:,.0f}" if q["price"] >= 1000 else f"{q['price']:,.2f}"
            col.metric(label, val, f"{delta:+.2f}%" if delta is not None else None)
        else:
            col.metric(label, "n/a")
    if not got_any:
        st.warning(NETWORK_HINT)
        return

    left, right = st.columns([1, 1])
    with left:
        st.subheader("Sectors (ETF proxies)")
        rows = [{"Sector": label, "Day": (quote_for(sym) or {}).get("day_change_pct")}
                for sym, label in SECTOR_ETFS]
        df = pd.DataFrame(rows).sort_values("Day", ascending=False, na_position="last")
        signed_table(df, ["Day"], {"Day": fmt_pct})
    with right:
        gainers, losers = movers()
        st.subheader("Movers")
        if gainers or losers:
            g = pd.DataFrame(gainers)[["ticker", "name", "day_change_pct"]] if gainers else pd.DataFrame()
            l = pd.DataFrame(losers)[["ticker", "name", "day_change_pct"]] if losers else pd.DataFrame()
            c1, c2 = st.columns(2)
            with c1:
                st.caption("Top gainers")
                if not g.empty:
                    signed_table(g.rename(columns={"ticker": "Ticker", "name": "Name",
                                                   "day_change_pct": "Day"}),
                                 ["Day"], {"Day": fmt_pct})
            with c2:
                st.caption("Top losers")
                if not l.empty:
                    signed_table(l.rename(columns={"ticker": "Ticker", "name": "Name",
                                                   "day_change_pct": "Day"}),
                                 ["Day"], {"Day": fmt_pct})
        else:
            st.caption("Movers unavailable.")


def page_screener() -> None:
    st.subheader("Screener")
    preset = st.selectbox("Preset", ["custom"] + sorted(screener.PRESETS),
                          help="Presets are predefined filter sets; pick 'custom' to set your own.")
    limit = st.slider("Max results", 5, 50, 15)
    if preset != "custom":
        criteria = screener.ScreenCriteria.from_preset(preset, limit=limit)
    else:
        c1, c2, c3 = st.columns(3)
        with c1:
            sector = st.selectbox("Sector", ["any"] + universe.sectors())
            trend = st.radio("Trend filter", ["any", "above 200-day avg", "below 200-day avg"])
        with c2:
            rsi_lo, rsi_hi = st.slider("RSI range", 0, 100, (0, 100))
            min_ret_3m = st.number_input("Min 3-month return %", value=None, placeholder="none")
        with c3:
            max_pe = st.number_input("Max P/E", value=None, placeholder="none")
            min_cap = st.number_input("Min market cap ($B)", value=None, placeholder="none")
            min_div = st.number_input("Min dividend yield %", value=None, placeholder="none")
        sort = st.selectbox("Sort by", ["ret_3m", "ret_1m", "ret_1y", "rsi", "wk52_pos",
                                        "pe", "cap_b", "div_yield"])
        criteria = screener.ScreenCriteria(
            sector=None if sector == "any" else sector,
            min_rsi=float(rsi_lo) if rsi_lo > 0 else None,
            max_rsi=float(rsi_hi) if rsi_hi < 100 else None,
            above_sma200=trend == "above 200-day avg",
            below_sma200=trend == "below 200-day avg",
            min_ret_3m=min_ret_3m,
            max_pe=max_pe, min_cap_b=min_cap, min_div_yield=min_div,
            sort=sort, ascending=sort in ("rsi", "pe"), limit=limit,
        )
    if st.button("Run screen", type="primary"):
        with st.spinner("Screening the universe…"):
            df = screener.run(criteria)
        if df.empty:
            st.warning("No matches — or market data is unavailable from this network.")
            return
        show = df.reset_index().rename(columns={
            "index": "Ticker", "ticker": "Ticker", "sector": "Sector", "price": "Price",
            "rsi": "RSI", "ret_1m": "1M", "ret_3m": "3M", "ret_1y": "1Y",
            "wk52_pos": "52w pos", "above_sma200": "Above 200d",
            "pe": "P/E", "cap_b": "Cap $B", "div_yield": "Div %"})
        keep = [c for c in ["Ticker", "Sector", "Price", "RSI", "1M", "3M", "1Y",
                            "52w pos", "Above 200d", "P/E", "Cap $B", "Div %"] if c in show.columns]
        signed_table(show[keep], ["1M", "3M", "1Y"],
                     {"Price": "{:,.2f}", "RSI": "{:.0f}", "1M": fmt_pct, "3M": fmt_pct,
                      "1Y": fmt_pct, "52w pos": "{:.0%}", "P/E": "{:.1f}",
                      "Cap $B": "{:,.0f}", "Div %": "{:.2f}"})


def page_portfolio() -> None:
    pf = Portfolio.load()
    st.subheader("Portfolio")
    if pf.holdings:
        quotes = quotes_for(tuple(pf.tickers()))
        v = pf.valuation(quotes)
        m1, m2, m3 = st.columns(3)
        day = v.get("day_change_abs")
        m1.metric("Total value", f"${v['total_value']:,.2f}",
                  f"{day:+,.2f} today" if day is not None else None,
                  help="Holdings at latest prices, plus cash")
        gain = v.get("total_gain_pct")
        gain_abs = v["invested_value"] - v["total_cost"] if v["complete"] else None
        m2.metric("Total gain", fmt_num(gain_abs, "${:+,.2f}"),
                  fmt_pct(gain) if gain is not None else None)
        m3.metric("Cash", f"${pf.cash:,.2f}")
        if not v["complete"]:
            st.warning(NETWORK_HINT)

        rows = pd.DataFrame(v["rows"]).rename(columns={
            "ticker": "Ticker", "shares": "Shares", "cost_basis": "Avg cost",
            "price": "Price", "value": "Value", "day_change_pct": "Day",
            "gain_pct": "Gain", "gain_abs": "Gain $", "weight_pct": "Weight %"})
        signed_table(rows[["Ticker", "Shares", "Avg cost", "Price", "Value",
                           "Day", "Gain", "Gain $", "Weight %"]],
                     ["Day", "Gain", "Gain $"],
                     {"Shares": "{:g}", "Avg cost": "{:,.2f}", "Price": "{:,.2f}",
                      "Value": "${:,.2f}", "Day": fmt_pct, "Gain": fmt_pct,
                      "Gain $": "${:+,.2f}", "Weight %": "{:.1f}%"})

        weights = rows.dropna(subset=["Weight %"]) if "Weight %" in rows else pd.DataFrame()
        if not weights.empty:
            st.markdown("**Allocation** (% of portfolio)")
            chart_df = weights.set_index("Ticker")[["Weight %"]]
            try:
                st.bar_chart(chart_df, color=ACCENT, horizontal=True)
            except TypeError:
                st.bar_chart(chart_df, color=ACCENT)

        choices = pf.tickers()
        pick = st.selectbox("Price history", choices)
        hist = history_for(tuple(choices))
        if not hist.empty and pick in hist.columns:
            st.line_chart(hist[[pick]].dropna(), color=ACCENT)
    else:
        st.info("Portfolio is empty — add your first position below.")

    with st.expander("Manage holdings"):
        st.caption("Changes save to portfolio.json. On Streamlit Cloud the file resets "
                   "when the app restarts — download it below and commit it to the repo "
                   "to make changes permanent (the Sunday report reads the committed file).")
        f1, f2, f3 = st.columns(3)
        with f1:
            with st.form("buy"):
                st.markdown("**Buy / add**")
                t = st.text_input("Ticker")
                s = st.number_input("Shares", min_value=0.0, step=1.0)
                p = st.number_input("Price paid", min_value=0.0, step=0.01)
                if st.form_submit_button("Add") and t and s > 0:
                    pf.add(t, s, p)
                    pf.save()
                    clear_caches()
                    st.rerun()
        with f2:
            with st.form("sell"):
                st.markdown("**Sell / remove**")
                t = st.text_input("Ticker")
                s = st.number_input("Shares (0 = all)", min_value=0.0, step=1.0)
                if st.form_submit_button("Remove") and t:
                    try:
                        pf.remove(t, s if s > 0 else None)
                        pf.save()
                        clear_caches()
                        st.rerun()
                    except KeyError as e:
                        st.error(str(e))
        with f3:
            with st.form("cash"):
                st.markdown("**Cash**")
                amount = st.number_input("Cash balance", min_value=0.0,
                                         value=float(pf.cash), step=100.0)
                if st.form_submit_button("Set"):
                    pf.cash = amount
                    pf.save()
                    st.rerun()
        st.download_button("Download portfolio.json",
                           data=json.dumps({
                               "cash": pf.cash,
                               "holdings": [{"ticker": h.ticker, "shares": h.shares,
                                             "cost_basis": h.cost_basis} for h in pf.holdings],
                           }, indent=2),
                           file_name="portfolio.json", mime="application/json")


def page_analyze() -> None:
    st.subheader("Recommendations")
    st.caption("Rule-based signals from public data — decision support, not financial advice. "
               "Every call lists the rules that fired; thresholds live in stockterminal/analysis.py.")
    pf = Portfolio.load()
    if not pf.holdings:
        st.info("Portfolio is empty — nothing to analyze.")
        return
    with st.spinner("Fetching data and scoring…"):
        quotes = quotes_for(tuple(pf.tickers()))
        v = pf.valuation(quotes)
        closes = history_for(tuple(pf.tickers()))
        if closes.empty:
            st.warning(NETWORK_HINT)
            return
        recs = order([recommend(m) for m in holding_metrics(pf, closes, v)])
    for r in recs:
        with st.container(border=True):
            st.markdown(f"{BADGE.get(r.action, '')} **{r.ticker} — {r.action}** "
                        f"&nbsp; <small>score {r.score:+.1f}</small>", unsafe_allow_html=True)
            for reason in r.reasons:
                st.markdown(f"- {reason}")


def page_report() -> None:
    st.subheader("Weekly report")
    st.caption("The same report the Sunday automation generates: market recap, "
               "portfolio P/L, recommendations, and fresh screener ideas.")
    if st.button("Generate now", type="primary"):
        pf = Portfolio.load()
        with st.spinner("Building report (this fetches a lot of data)…"):
            md = report.build(pf)
        st.markdown(md)
        st.download_button("Download markdown", data=md,
                           file_name="weekly-report.md", mime="text/markdown")


PAGES = {
    "Market": page_market,
    "Screener": page_screener,
    "Portfolio": page_portfolio,
    "Analyze": page_analyze,
    "Weekly report": page_report,
}

st.sidebar.title("📈 Stockterminal")
choice = st.sidebar.radio("Page", list(PAGES), label_visibility="collapsed")
st.sidebar.caption("US market terminal: screener, portfolio, and rule-based "
                   "buy/hold/trim/sell tips. Not financial advice.")
PAGES[choice]()
