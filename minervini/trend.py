"""Stage 2 Trend Template.

Eight non-negotiable checks from Think and Trade Like a Champion.
A stock has to pass all eight before the chart setups are buyable,
except a power play that is just leaving a quiet Stage 1 base.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd


@dataclass
class TrendCheck:
    name: str
    passed: bool
    detail: str


@dataclass
class TrendTemplate:
    passed: bool
    checks: list[TrendCheck] = field(default_factory=list)
    sma50: float | None = None
    sma150: float | None = None
    sma200: float | None = None
    rs_rank: int | None = None
    rs_method: str = ""
    above_low_pct: float | None = None
    below_high_pct: float | None = None
    preferred_notes: list[str] = field(default_factory=list)

    def summary(self) -> str:
        done = sum(1 for c in self.checks if c.passed)
        state = "PASS" if self.passed else "FAIL"
        return f"Trend Template {state} ({done}/8)"

    def failures(self) -> list[str]:
        return [f"{c.name}: {c.detail}" for c in self.checks if not c.passed]


def _sma(series: pd.Series, window: int) -> pd.Series:
    return series.rolling(window, min_periods=window).mean()


def relative_strength_score(close: pd.Series, spy_close: pd.Series) -> float | None:
    """Weighted excess return versus SPY: 40% 3-month, 20% each of 6, 9, and 12 months.

    This plays the same role as the IBD relative-strength rank he requires.
    IBD's own rank is proprietary, so the scanner ranks this score inside the
    universe you actually scan.
    """
    left, right = close.align(spy_close, join="inner")
    if len(left) < 253:
        return None
    weights = ((63, 0.40), (126, 0.20), (189, 0.20), (252, 0.20))
    score = 0.0
    for bars, weight in weights:
        stock_ret = left.iloc[-1] / left.iloc[-bars] - 1.0
        market_ret = right.iloc[-1] / right.iloc[-bars] - 1.0
        score += weight * (stock_ret - market_ret)
    return float(score)


def rs_line_change(close: pd.Series, spy_close: pd.Series, bars: int) -> float | None:
    left, right = close.align(spy_close, join="inner")
    if len(left) <= bars:
        return None
    line = left / right
    base = line.iloc[-bars - 1]
    if base == 0 or pd.isna(base):
        return None
    return float(line.iloc[-1] / base - 1.0)


def percentile_ranks(scores: dict[str, float | None]) -> dict[str, int | None]:
    usable = {k: v for k, v in scores.items() if v is not None}
    if not usable:
        return {k: None for k in scores}
    ordered = sorted(usable, key=lambda key: usable[key])
    last = len(ordered) - 1
    ranks: dict[str, int | None] = {k: None for k in scores}
    if last == 0:
        ranks[ordered[0]] = 50
        return ranks
    for index, symbol in enumerate(ordered):
        ranks[symbol] = int(round(1 + 98 * index / last))
    return ranks


def evaluate_trend(
    daily: pd.DataFrame,
    spy_close: pd.Series | None = None,
    rs_rank: int | None = None,
    universe_size: int = 1,
    market_name: str = "SPY",
) -> TrendTemplate:
    close = daily["Close"].astype(float)
    result = TrendTemplate(passed=False, rs_rank=rs_rank)
    if len(close) < 252:
        result.checks.append(
            TrendCheck(
                "History",
                False,
                "needs a full year of daily bars before the Trend Template can pass",
            )
        )
        return result

    sma50 = _sma(close, 50)
    sma150 = _sma(close, 150)
    sma200 = _sma(close, 200)
    price = float(close.iloc[-1])
    s50 = float(sma50.iloc[-1])
    s150 = float(sma150.iloc[-1])
    s200 = float(sma200.iloc[-1])
    result.sma50, result.sma150, result.sma200 = s50, s150, s200

    high_52 = float(daily["High"].iloc[-252:].max())
    low_52 = float(daily["Low"].iloc[-252:].min())
    above_low = price / low_52 - 1.0 if low_52 else 0.0
    below_high = 1.0 - price / high_52 if high_52 else 1.0
    result.above_low_pct = above_low
    result.below_high_pct = below_high

    month_ago = float(sma200.iloc[-21])
    five_months_ago = float(sma200.iloc[-105]) if len(sma200.dropna()) >= 105 else None
    rising_month = s200 > month_ago
    rising_preferred = five_months_ago is not None and s200 > five_months_ago

    rs_change_6w = None
    rs_change_13w = None
    if spy_close is not None:
        rs_change_6w = rs_line_change(close, spy_close, 30)
        rs_change_13w = rs_line_change(close, spy_close, 65)

    strong_rs_downtrend = rs_change_6w is not None and rs_change_6w <= -0.03
    rank_is_real = universe_size >= 30 and rs_rank is not None
    if rank_is_real:
        rs_ok = rs_rank >= 70 and not strong_rs_downtrend
        rs_detail = f"rank {rs_rank} inside this scan"
        result.rs_method = "percentile inside the scanned universe"
    else:
        # A 1-99 rank of three tickers is meaningless. Compare with SPY instead.
        excess = relative_strength_score(close, spy_close) if spy_close is not None else None
        rs_ok = excess is not None and excess > 0 and not strong_rs_downtrend
        if excess is None:
            rs_detail = f"not enough history to compare with {market_name}"
        else:
            rs_detail = (
                f"outperforming {market_name} on a 3/6/9/12-month blend ({excess:+.1%})"
                if rs_ok
                else f"not ahead of {market_name} on a 3/6/9/12-month blend ({excess:+.1%})"
            )
        result.rs_method = f"versus {market_name}, because this scan has fewer than 30 symbols"
        result.rs_rank = None

    if strong_rs_downtrend:
        rs_detail += f"; RS line is down {rs_change_6w:.1%} over 6 weeks"

    checks = [
        TrendCheck(
            "Price above the 150-day and 200-day",
            price > s150 and price > s200,
            f"price {price:.2f}, 150-day {s150:.2f}, 200-day {s200:.2f}",
        ),
        TrendCheck(
            "150-day above the 200-day",
            s150 > s200,
            f"150-day {s150:.2f} vs 200-day {s200:.2f}",
        ),
        TrendCheck(
            "200-day rising for at least 1 month",
            rising_month,
            f"200-day {s200:.2f} vs {month_ago:.2f} a month ago",
        ),
        TrendCheck(
            "50-day above the 150-day and 200-day",
            s50 > s150 and s50 > s200,
            f"50-day {s50:.2f}",
        ),
        TrendCheck(
            "At least 25% above the 52-week low",
            above_low >= 0.25,
            f"{above_low:.1%} above the 52-week low of {low_52:.2f}",
        ),
        TrendCheck(
            "Within 25% of the 52-week high",
            below_high <= 0.25,
            f"{below_high:.1%} below the 52-week high of {high_52:.2f}",
        ),
        TrendCheck("Relative strength", rs_ok, rs_detail),
        TrendCheck(
            "Price above the 50-day",
            price > s50,
            f"price {price:.2f} vs 50-day {s50:.2f}",
        ),
    ]
    result.checks = checks
    result.passed = all(check.passed for check in checks)

    if above_low >= 1.0:
        result.preferred_notes.append(
            "Price is at least double the 52-week low, the stronger profile he prefers."
        )
    elif above_low >= 0.25:
        result.preferred_notes.append(
            "Clears the 25% rule, but the biggest winners are often 100% or more above the 52-week low."
        )
    if rising_month and not rising_preferred:
        result.preferred_notes.append(
            "The 200-day is up over the last month. He prefers that slope to have been rising for 4 to 5 months."
        )
    if rs_change_13w is not None and rs_change_13w > 0:
        result.preferred_notes.append("RS line has been rising for 13 weeks.")
    elif rs_change_6w is not None and rs_change_6w > 0:
        result.preferred_notes.append(
            "RS line is up over 6 weeks. He prefers 13 weeks or longer."
        )
    if rank_is_real and rs_rank is not None and 70 <= rs_rank < 90:
        result.preferred_notes.append(
            f"RS rank {rs_rank} clears 70. The names he likes best usually sit in the 90s."
        )
    return result
