"""Rule-based recommendation engine: BUY / HOLD / TRIM / SELL per holding.

The engine scores each position on trend, momentum, valuation, position P/L and
portfolio concentration, then maps the result to an action with human-readable
reasons. It is deliberately transparent — every recommendation lists the rules
that fired. This is decision support, not financial advice.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

BUY, HOLD, TRIM, SELL = "BUY", "HOLD", "TRIM", "SELL"

# Thresholds, named so the rules below read like the checklist they are.
CONCENTRATION_TRIM = 25.0      # % of portfolio in one name
CONCENTRATION_HEAVY = 35.0
BIG_LOSS_PCT = -25.0           # loss that triggers a sell review
BIG_GAIN_PCT = 80.0            # gain that triggers a trim review when position is large
LARGE_WEIGHT = 15.0
RSI_OVERBOUGHT = 75.0
RSI_OVERSOLD = 30.0
PE_CHEAP = 18.0
PE_EXPENSIVE = 50.0


@dataclass
class HoldingMetrics:
    """Inputs to the engine for one position. NaN/None for anything unknown."""
    ticker: str
    price: float
    cost_basis: float
    weight_pct: float                 # % of total portfolio value
    rsi: float = float("nan")
    sma50: float = float("nan")
    sma200: float = float("nan")
    ret_3m: float = float("nan")      # % return, trailing 3 months
    wk52_pos: float = float("nan")    # 0..1 position in 52-week range
    pe: float | None = None
    analyst_upside_pct: float | None = None  # (target - price) / price * 100
    sector: str = ""


@dataclass
class Recommendation:
    ticker: str
    action: str
    score: float
    reasons: list[str] = field(default_factory=list)


def _known(x) -> bool:
    return x is not None and not (isinstance(x, float) and math.isnan(x))


def recommend(m: HoldingMetrics) -> Recommendation:
    score = 0.0
    reasons: list[str] = []
    sell_flag = False
    trim_flag = False

    gain_pct = ((m.price / m.cost_basis - 1.0) * 100.0
                if m.cost_basis and _known(m.price) else float("nan"))

    # Trend
    above200 = _known(m.sma200) and m.price > m.sma200
    below200 = _known(m.sma200) and m.price <= m.sma200
    if above200:
        score += 1.5
        reasons.append("uptrend: price above 200-day average")
    elif below200:
        score -= 1.5
        reasons.append("downtrend: price below 200-day average")
    if _known(m.sma50):
        if m.price > m.sma50:
            score += 0.5
        else:
            score -= 0.5
            reasons.append("trading below 50-day average")

    # Momentum
    if _known(m.ret_3m):
        if m.ret_3m > 10:
            score += 0.5
            reasons.append(f"strong 3-month momentum ({m.ret_3m:+.0f}%)")
        elif m.ret_3m < -10:
            score -= 0.5
            reasons.append(f"weak 3-month momentum ({m.ret_3m:+.0f}%)")

    # RSI
    if _known(m.rsi):
        if m.rsi >= RSI_OVERBOUGHT:
            score -= 1.0
            reasons.append(f"overbought (RSI {m.rsi:.0f})")
        elif m.rsi <= RSI_OVERSOLD:
            if above200:
                score += 0.75
                reasons.append(f"oversold dip in an uptrend (RSI {m.rsi:.0f})")
            else:
                score -= 0.5
                reasons.append(f"oversold and in a downtrend (RSI {m.rsi:.0f}) — possible falling knife")

    # Valuation
    if _known(m.pe) and m.pe > 0:
        if m.pe < PE_CHEAP:
            score += 0.5
            reasons.append(f"reasonable valuation (P/E {m.pe:.0f})")
        elif m.pe > PE_EXPENSIVE:
            score -= 0.5
            reasons.append(f"rich valuation (P/E {m.pe:.0f})")

    # 52-week range extremes
    if _known(m.wk52_pos):
        if m.wk52_pos >= 0.95 and _known(m.rsi) and m.rsi >= 70:
            score -= 0.5
            reasons.append("at 52-week high and overbought")
        elif m.wk52_pos <= 0.10 and below200:
            score -= 0.75
            reasons.append("near 52-week low in a downtrend")

    # Analyst targets
    if _known(m.analyst_upside_pct):
        if m.analyst_upside_pct > 25:
            score += 0.5
            reasons.append(f"analyst target {m.analyst_upside_pct:+.0f}% above price")
        elif m.analyst_upside_pct < -10:
            score -= 0.5
            reasons.append(f"price {-m.analyst_upside_pct:.0f}% above analyst target")

    # Position P/L discipline
    if _known(gain_pct):
        if gain_pct <= BIG_LOSS_PCT and below200:
            sell_flag = True
            reasons.append(f"down {gain_pct:.0f}% from cost with a broken trend — cut losses")
        elif gain_pct >= BIG_GAIN_PCT and _known(m.weight_pct) and m.weight_pct >= LARGE_WEIGHT:
            trim_flag = True
            reasons.append(f"up {gain_pct:.0f}% and now {m.weight_pct:.0f}% of portfolio — take some profit")

    # Concentration (never a reason to SELL outright, only to TRIM)
    if _known(m.weight_pct):
        if m.weight_pct >= CONCENTRATION_HEAVY:
            trim_flag = True
            reasons.append(f"very concentrated ({m.weight_pct:.0f}% of portfolio)")
        elif m.weight_pct >= CONCENTRATION_TRIM:
            trim_flag = True
            reasons.append(f"concentrated ({m.weight_pct:.0f}% of portfolio)")

    if sell_flag or score <= -2.5:
        action = SELL
        if score <= -2.5 and not sell_flag:
            reasons.append("multiple negative signals stacked")
    elif trim_flag:
        action = TRIM
    elif score <= -1.0:
        action = TRIM if _known(gain_pct) and gain_pct > 0 else SELL
        reasons.append("weak technical picture" + (" — protect gains" if action == TRIM else ""))
    elif score >= 2.0:
        action = BUY
        reasons.append("healthy trend — candidate for adding on dips")
    else:
        action = HOLD
        if not reasons:
            reasons.append("no strong signals either way")

    return Recommendation(m.ticker, action, round(score, 2), reasons)


def order(recs: list[Recommendation]) -> list[Recommendation]:
    """Most actionable first: SELL, TRIM, BUY, HOLD."""
    rank = {SELL: 0, TRIM: 1, BUY: 2, HOLD: 3}
    return sorted(recs, key=lambda r: (rank.get(r.action, 9), r.score))
