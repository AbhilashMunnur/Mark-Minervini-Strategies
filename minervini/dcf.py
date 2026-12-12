"""FCFE discounted-cash-flow multiple for operating companies.

Yahoo free cash flow is operating cash flow minus capex. Operating cash flow
is after interest, so that figure is free cash flow to equity (FCFE), not
FCFF. The model therefore:

- discounts FCFE at a 12% cost of equity
- adds cash
- does not subtract debt (interest is already out of FCFE; subtracting debt
  would count leverage twice)
- uses a normalized base: the average of up to three annual FCF years
- grows that base with a blend of FCF history and SEPA rates, capped at 15%
- fades growth over years 6–10 to a 4.5% terminal rate
- skips banks, NBFCs, and insurers, where this cash-flow shape does not fit

The chip is equity value per share divided by the market price.
"""

from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass
from pathlib import Path

CACHE_DIR = Path(__file__).resolve().parents[1] / ".cache" / "dcf"
CACHE_HOURS = 24
CACHE_VERSION = 3

COST_OF_EQUITY = 0.12
TERMINAL_GROWTH = 0.045
HIGH_GROWTH_YEARS = 5
FADE_YEARS = 5
GROWTH_CAP = 0.15
DEFAULT_GROWTH = 0.08
NORMALIZE_YEARS = 3

FINANCIAL_SECTORS = {"bank", "finance", "financial services"}


@dataclass
class DcfResult:
    multiple: float | None = None
    intrinsic_value: float | None = None
    label: str = ""
    basis: str = ""
    growth: float | None = None
    note: str = ""

    def payload(self) -> dict:
        data = asdict(self)
        if self.multiple is not None:
            data["multiple"] = round(float(self.multiple), 3)
        if self.intrinsic_value is not None:
            data["intrinsic_value"] = round(float(self.intrinsic_value), 2)
        if self.growth is not None:
            data["growth"] = round(float(self.growth), 4)
        return data


def format_multiple(multiple: float | None) -> str:
    if multiple is None:
        return ""
    if multiple >= 10:
        return f"{multiple:.0f}x"
    if 0 < multiple < 0.1:
        return f"{multiple:.2f}x"
    return f"{multiple:.1f}x"


def is_financial(sector: str | None = None, industry: str | None = None) -> bool:
    sector_l = (sector or "").strip().lower()
    industry_l = (industry or "").strip().lower()
    if sector_l in FINANCIAL_SECTORS or "bank" in sector_l:
        return True
    keys = ("bank", "nbfc", "insurance", "financial", "capital markets", "credit")
    return any(key in industry_l for key in keys)


def sepa_growth(earnings_growth: float | None, sales_growth: float | None) -> float | None:
    values = [g for g in (earnings_growth, sales_growth) if g is not None]
    if not values:
        return None
    return sum(values) / len(values)


def fcf_cagr(fcf_newest_first: list[float]) -> float | None:
    # Same window as the normalized base, so one old outlier year cannot dominate growth.
    series = [v for v in fcf_newest_first if v is not None][:NORMALIZE_YEARS]
    if len(series) < 3:
        return None
    latest, oldest = series[0], series[-1]
    years = len(series) - 1
    if latest <= 0 or oldest <= 0 or years <= 0:
        return None
    return (latest / oldest) ** (1.0 / years) - 1.0


def normalized_fcf(fcf_newest_first: list[float]) -> float | None:
    usable = [float(v) for v in fcf_newest_first[:NORMALIZE_YEARS] if v is not None]
    if not usable:
        return None
    average = sum(usable) / len(usable)
    return average if average > 0 else None


def sustainable_growth(
    *,
    fcf_history: list[float] | None = None,
    earnings_growth: float | None = None,
    sales_growth: float | None = None,
) -> float:
    hist = fcf_cagr(fcf_history or [])
    sepa = sepa_growth(earnings_growth, sales_growth)
    if hist is not None and sepa is not None:
        growth = 0.5 * hist + 0.5 * sepa
    elif hist is not None:
        growth = hist
    elif sepa is not None:
        growth = sepa
    else:
        growth = DEFAULT_GROWTH
    if growth < 0:
        growth = 0.0
    return min(GROWTH_CAP, growth)


def _fade_rates(start_growth: float) -> list[float]:
    rates: list[float] = []
    for year in range(1, HIGH_GROWTH_YEARS + FADE_YEARS + 1):
        if year <= HIGH_GROWTH_YEARS:
            rates.append(start_growth)
            continue
        weight = (year - HIGH_GROWTH_YEARS) / FADE_YEARS
        rates.append(start_growth * (1.0 - weight) + TERMINAL_GROWTH * weight)
    return rates


def equity_dcf(
    fcf0: float,
    growth: float,
    *,
    discount: float = COST_OF_EQUITY,
    terminal_g: float = TERMINAL_GROWTH,
) -> float | None:
    """Present value of projected FCFE plus terminal value. Cash is added later."""
    if fcf0 <= 0 or discount <= terminal_g:
        return None
    cash = float(fcf0)
    present = 0.0
    for year, rate in enumerate(_fade_rates(growth), start=1):
        cash *= 1.0 + rate
        present += cash / (1.0 + discount) ** year
    terminal = cash * (1.0 + terminal_g) / (discount - terminal_g)
    present += terminal / (1.0 + discount) ** (HIGH_GROWTH_YEARS + FADE_YEARS)
    return present


def value_multiple(
    *,
    fcf0: float,
    shares: float,
    price: float,
    cash: float = 0.0,
    fcf_history: list[float] | None = None,
    earnings_growth: float | None = None,
    sales_growth: float | None = None,
    growth: float | None = None,
) -> DcfResult:
    g = growth if growth is not None else sustainable_growth(
        fcf_history=fcf_history,
        earnings_growth=earnings_growth,
        sales_growth=sales_growth,
    )
    operating = equity_dcf(fcf0, g)
    if operating is None or shares <= 0 or price <= 0:
        return DcfResult(note="DCF could not be computed from the cash and share inputs.")
    equity = operating + max(cash, 0.0)
    if equity <= 0:
        return DcfResult(
            multiple=0.0,
            intrinsic_value=0.0,
            label="0.0x",
            growth=g,
            note="Model equity value is not positive.",
        )
    intrinsic = equity / shares
    multiple = intrinsic / price
    return DcfResult(
        multiple=multiple,
        intrinsic_value=intrinsic,
        label=format_multiple(multiple),
        growth=g,
        basis="fcfe",
        note=(
            f"FCFE DCF: 3-year average free cash flow, {COST_OF_EQUITY:.0%} cost of equity, "
            f"{g:.0%} near-term growth fading to {TERMINAL_GROWTH:.1%}. Debt is not subtracted "
            "because free cash flow is already after interest."
        ),
    )


def _bare(symbol: str) -> str:
    return symbol.upper().strip().removesuffix(".NS").removesuffix(".BO")


def _cache_path(symbol: str) -> Path:
    return CACHE_DIR / f"{_bare(symbol)}.json"


def _read_cache(symbol: str) -> dict | None:
    path = _cache_path(symbol)
    if not path.exists():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None
    fetched = payload.get("fetched_at")
    try:
        age_h = (time.time() - float(fetched)) / 3600
    except (TypeError, ValueError):
        return None
    if age_h > CACHE_HOURS or payload.get("version") != CACHE_VERSION:
        return None
    return payload


def _write_cache(symbol: str, payload: dict) -> None:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    payload = dict(payload)
    payload["fetched_at"] = time.time()
    payload["version"] = CACHE_VERSION
    _cache_path(symbol).write_text(json.dumps(payload), encoding="utf-8")


def _num(value) -> float | None:
    try:
        if value is None:
            return None
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number != number:
        return None
    return number


def _fcf_history(symbol: str) -> list[float]:
    import yfinance as yf

    try:
        cashflow = yf.Ticker(symbol).cashflow
    except Exception:
        return []
    if cashflow is None or cashflow.empty:
        return []
    row = None
    for name in ("Free Cash Flow", "FreeCashFlow"):
        if name in cashflow.index:
            row = cashflow.loc[name]
            break
    if row is None and "Operating Cash Flow" in cashflow.index and "Capital Expenditure" in cashflow.index:
        row = cashflow.loc["Operating Cash Flow"] + cashflow.loc["Capital Expenditure"]
    if row is None:
        return []
    values: list[float] = []
    for item in row.tolist():
        number = _num(item)
        if number is not None:
            values.append(number)
    return values


def _shares(info: dict, price: float | None) -> float | None:
    shares = _num(info.get("sharesOutstanding")) or _num(info.get("impliedSharesOutstanding"))
    market_cap = _num(info.get("marketCap"))
    implied = None
    if market_cap and price and price > 0:
        implied = market_cap / price
    if shares and implied and abs(shares - implied) / implied > 0.25:
        return implied
    return shares or implied


def _inputs(symbol: str, price: float | None) -> dict:
    import yfinance as yf

    ticker = yf.Ticker(symbol)
    info = {}
    try:
        info = ticker.info or {}
    except Exception:
        info = {}
    history = _fcf_history(symbol)
    live_price = price if price and price > 0 else (
        _num(info.get("currentPrice")) or _num(info.get("regularMarketPrice"))
    )
    return {
        "fcf_history": history,
        "fcf0": normalized_fcf(history),
        "shares": _shares(info, live_price),
        "cash": _num(info.get("totalCash")) or 0.0,
        "price": live_price,
        "yahoo_sector": info.get("sector") or "",
        "yahoo_industry": info.get("industry") or "",
    }


def load_dcf(
    symbol: str,
    *,
    price: float | None = None,
    earnings_growth: float | None = None,
    sales_growth: float | None = None,
    sector: str | None = None,
) -> DcfResult:
    yahoo = symbol if symbol.upper().endswith((".NS", ".BO")) else f"{_bare(symbol)}.NS"
    if is_financial(sector):
        return DcfResult(
            note="DCF n/a for banks, NBFCs, and insurers. Free-cash-flow DCF does not fit lenders."
        )

    cached = _read_cache(yahoo)
    if cached and cached.get("shares"):
        inputs = cached
    else:
        try:
            inputs = _inputs(yahoo, price)
        except Exception:
            return DcfResult(note="DCF inputs unavailable from the data feed.")
        _write_cache(yahoo, inputs)

    if is_financial(sector, inputs.get("yahoo_industry")) or is_financial(
        inputs.get("yahoo_sector"), inputs.get("yahoo_industry")
    ):
        return DcfResult(
            note="DCF n/a for banks, NBFCs, and insurers. Free-cash-flow DCF does not fit lenders."
        )

    history = [v for v in (inputs.get("fcf_history") or []) if _num(v) is not None]
    history = [float(v) for v in history]
    fcf0 = _num(inputs.get("fcf0"))
    if fcf0 is None:
        fcf0 = normalized_fcf(history)
    shares = _num(inputs.get("shares"))
    live_price = price if price and price > 0 else _num(inputs.get("price"))
    if fcf0 is None or fcf0 <= 0 or not shares or not live_price:
        return DcfResult(
            note="DCF n/a — normalized free cash flow is missing or not positive. Net income is not used as cash flow."
        )

    return value_multiple(
        fcf0=fcf0,
        shares=shares,
        price=live_price,
        cash=_num(inputs.get("cash")) or 0.0,
        fcf_history=history,
        earnings_growth=earnings_growth,
        sales_growth=sales_growth,
    )


def attach_dcf(cards: list[dict]) -> list[dict]:
    for card in cards:
        result = load_dcf(
            str(card.get("symbol") or ""),
            price=_num(card.get("price")),
            earnings_growth=_num(card.get("earnings_growth")),
            sales_growth=_num(card.get("sales_growth")),
            sector=str(card.get("sector") or ""),
        )
        payload = result.payload()
        card["dcf_multiple"] = payload["multiple"]
        card["dcf_intrinsic"] = payload["intrinsic_value"]
        card["dcf_label"] = result.label
        card["dcf_basis"] = result.basis
        card["dcf_growth"] = payload["growth"]
        card["dcf_note"] = result.note
    return cards
