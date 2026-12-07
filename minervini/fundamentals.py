"""SEPA earnings and sales check.

Trade Like a Stock Market Wizard treats earnings as the main fundamental driver
and wants sales to confirm them. Growth managers in that school look for at
least 20 to 25 percent year-over-year earnings increases; the real leaders
often do 30 to 40 percent or much more, and the growth should be accelerating.
Sales should show the same strong, accelerating character. A power play is the
one setup he will take without that fundamental proof.

India names use NSE Integrated Filing XBRL (as-filed quarterly EPS and sales).
US and fallback names use Yahoo Finance.
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd


@dataclass
class Fundamentals:
    summary: str
    earnings_growth: float | None = None
    sales_growth: float | None = None
    accelerating: bool | None = None
    leadership: bool = False
    source: str = ""


def _india_symbol(symbol: str) -> bool:
    upper = symbol.upper()
    return upper.endswith(".NS") or upper.endswith(".BO")


def _row(frame: pd.DataFrame, names: tuple[str, ...]) -> pd.Series | None:
    for name in names:
        if name in frame.index:
            return frame.loc[name]
    lowered = {str(idx).lower(): idx for idx in frame.index}
    for name in names:
        if name.lower() in lowered:
            return frame.loc[lowered[name.lower()]]
    return None


def _yoy(series: pd.Series) -> tuple[float | None, float | None]:
    values = pd.to_numeric(series, errors="coerce").dropna()
    if values.empty:
        return None, None
    values.index = pd.to_datetime(values.index)
    values = values.sort_index()
    if len(values) < 5:
        return None, None
    latest = float(values.iloc[-1])
    year_ago = float(values.iloc[-5])
    growth = None if year_ago == 0 else latest / year_ago - 1.0
    prior = None
    if len(values) >= 6:
        prev = float(values.iloc[-2])
        prev_base = float(values.iloc[-6])
        if prev_base != 0:
            prior = prev / prev_base - 1.0
    return growth, prior


def _from_statements(symbol: str) -> tuple[float | None, float | None, float | None]:
    import yfinance as yf

    frame = yf.Ticker(symbol).quarterly_income_stmt
    if frame is None or frame.empty:
        return None, None, None
    eps = _row(frame, ("Diluted EPS", "Basic EPS"))
    sales = _row(frame, ("Total Revenue", "Operating Revenue"))
    earnings_growth, earnings_prior = (None, None) if eps is None else _yoy(eps)
    sales_growth, _sales_prior = (None, None) if sales is None else _yoy(sales)
    return earnings_growth, sales_growth, earnings_prior


def _from_info(symbol: str) -> tuple[float | None, float | None]:
    import yfinance as yf

    info = yf.Ticker(symbol).info or {}
    earnings = info.get("earningsQuarterlyGrowth")
    sales = info.get("revenueGrowth")
    try:
        earnings = float(earnings) if earnings is not None else None
    except (TypeError, ValueError):
        earnings = None
    try:
        sales = float(sales) if sales is not None else None
    except (TypeError, ValueError):
        sales = None
    return earnings, sales


def _from_nse(symbol: str) -> tuple[float | None, float | None, float | None]:
    from minervini.nse_fundamentals import from_nse

    return from_nse(symbol)


def _build(
    earnings: float | None,
    sales: float | None,
    prior: float | None,
    source: str,
) -> Fundamentals:
    accelerating = None
    if earnings is not None and prior is not None:
        accelerating = earnings > prior + 0.05

    leadership = (
        earnings is not None
        and sales is not None
        and earnings >= 0.25
        and sales >= 0.20
    )
    parts: list[str] = []
    if earnings is not None:
        parts.append(f"quarterly earnings {earnings:+.0%}")
    else:
        parts.append("quarterly earnings n/a")
    if sales is not None:
        parts.append(f"sales {sales:+.0%}")
    else:
        parts.append("sales n/a")
    if accelerating is True:
        parts.append("earnings are accelerating")
    elif accelerating is False:
        parts.append("earnings are not accelerating")
    if source:
        parts.append(f"source {source}")

    if leadership and accelerating:
        tone = "SEPA leadership: strong and accelerating, with sales confirming."
    elif leadership:
        tone = "SEPA leadership: earnings and sales both clear the 25% / 20% floor."
    elif earnings is not None and earnings >= 0.25 and (sales is None or sales < 0.20):
        tone = "Earnings are strong, but sales are not confirming them. He treats that as lower-quality earnings."
    elif (
        sales is not None
        and sales >= 0.20
        and (earnings is None or earnings < 0.20)
        and (earnings is None or earnings >= 0)
    ):
        tone = "Sales look strong, but earnings are not yet showing the SEPA leadership profile."
    elif earnings is not None and earnings >= 0.20:
        tone = "Earnings clear the 20% area many growth managers use as a minimum. Not a full leadership profile."
    elif earnings is not None and earnings < 0:
        tone = "Earnings are shrinking. That fails the SEPA fundamental test."
    else:
        tone = "Fundamentals are not showing the strong earnings-and-sales profile."
    return Fundamentals(
        summary=tone + " " + ", ".join(parts) + ".",
        earnings_growth=earnings,
        sales_growth=sales,
        accelerating=accelerating,
        leadership=bool(leadership),
        source=source,
    )


def load_fundamentals(symbol: str) -> Fundamentals:
    earnings = sales = prior = None
    source = ""

    if _india_symbol(symbol):
        try:
            earnings, sales, prior = _from_nse(symbol)
            if earnings is not None or sales is not None:
                source = "NSE filings"
        except Exception:
            earnings = sales = prior = None

    if earnings is None and sales is None:
        try:
            earnings, sales, prior = _from_statements(symbol)
            if earnings is not None or sales is not None:
                source = "Yahoo"
        except Exception:
            earnings = sales = prior = None

    if earnings is None and sales is None:
        try:
            earnings, sales = _from_info(symbol)
            prior = None
            if earnings is not None or sales is not None:
                source = "Yahoo"
        except Exception:
            return Fundamentals("Fundamentals unavailable from the data feed.")

    if earnings is None and sales is None:
        return Fundamentals("Fundamentals unavailable from the data feed.")

    return _build(earnings, sales, prior, source)
