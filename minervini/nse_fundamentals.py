"""Quarterly EPS and sales from NSE Integrated Filing XBRL.

Official as-filed numbers via NSE's public integrated-filing-results list and
the XBRL attached to each filing. Prefer consolidated; fall back to standalone.
"""

from __future__ import annotations

import json
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

import requests

NSE_HOME = "https://www.nseindia.in"
NSE_API = f"{NSE_HOME}/api/integrated-filing-results"
CACHE_DIR = Path(".cache/nse_fundamentals")
CACHE_HOURS = 24

EPS_KEYS = (
    "BasicEarningsLossPerShareFromContinuingAndDiscontinuedOperations",
    "DilutedEarningsLossPerShareFromContinuingAndDiscontinuedOperations",
    "BasicEarningsLossPerShareFromContinuingOperations",
    "DilutedEarningsLossPerShareFromContinuingOperations",
    # Banking / older integrated forms
    "BasicEarningsPerShareAfterExtraordinaryItems",
    "DilutedEarningsPerShareAfterExtraordinaryItems",
    "BasicEarningsPerShareBeforeExtraordinaryItems",
    "DilutedEarningsPerShareBeforeExtraordinaryItems",
)
REV_KEYS = (
    "RevenueFromOperations",
    "IncomeFromOperations",
    "InterestEarned",
)

_SESSION: requests.Session | None = None


def _session() -> requests.Session:
    global _SESSION
    if _SESSION is not None:
        return _SESSION
    session = requests.Session()
    session.headers.update(
        {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/141.0.0.0 Safari/537.36"
            ),
            "Accept": "application/json, text/plain, */*",
            "Accept-Language": "en-US,en;q=0.9",
            "Referer": f"{NSE_HOME}/",
        }
    )
    session.get(NSE_HOME, timeout=60)
    _SESSION = session
    return session


def _parse_period(xml_bytes: bytes) -> dict[str, float | str]:
    out: dict[str, float | str] = {}
    for el in ET.fromstring(xml_bytes).iter():
        if el.attrib.get("contextRef") != "OneD" or not (el.text and el.text.strip()):
            continue
        name = el.tag.split("}")[-1]
        if "unitRef" in el.attrib:
            try:
                out[name] = float(el.text)
            except ValueError:
                out[name] = el.text.strip()
        else:
            out[name] = el.text.strip()
    return out


def _pick(facts: dict[str, float | str], keys: tuple[str, ...]) -> float | None:
    for key in keys:
        value = facts.get(key)
        if isinstance(value, (int, float)):
            return float(value)
    return None


def _parse_qe(value: str) -> datetime:
    return datetime.strptime(value, "%d-%b-%Y")


def _cache_path(symbol: str) -> Path:
    return CACHE_DIR / f"{symbol.upper()}.json"


def _load_cache(symbol: str) -> dict | None:
    path = _cache_path(symbol)
    if not path.exists():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None
    fetched = payload.get("fetched_at")
    if not fetched:
        return None
    try:
        when = datetime.fromisoformat(fetched)
    except ValueError:
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    age_h = (datetime.now(timezone.utc) - when).total_seconds() / 3600
    if age_h > CACHE_HOURS:
        return None
    return payload


def _save_cache(symbol: str, quarters: list[dict]) -> None:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    payload = {
        "symbol": symbol.upper(),
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "quarters": quarters,
    }
    _cache_path(symbol).write_text(json.dumps(payload, indent=2), encoding="utf-8")


def _list_filings(symbol: str) -> list[dict]:
    session = _session()
    response = session.get(
        NSE_API,
        params={
            "index": "equities",
            "type": "Integrated Filing- Financials",
            "symbol": symbol.upper(),
            "page": 1,
            "size": 50,
        },
        timeout=60,
    )
    response.raise_for_status()
    payload = response.json()
    filings = payload.get("data") if isinstance(payload, dict) else payload
    return filings if isinstance(filings, list) else []


def _select_quarter_filings(filings: list[dict]) -> list[dict]:
    """Newest-first unique quarters, preferring consolidated over standalone."""
    by_key: dict[tuple[str, str], dict] = {}
    for filing in filings:
        qe = filing.get("qe_Date")
        basis = filing.get("consolidated") or ""
        if not qe or basis not in {"Consolidated", "Standalone"}:
            continue
        key = (qe, basis)
        if key not in by_key:
            by_key[key] = filing

    chosen: dict[str, dict] = {}
    for (qe, basis), filing in by_key.items():
        current = chosen.get(qe)
        if current is None:
            chosen[qe] = filing
        elif basis == "Consolidated" and current.get("consolidated") != "Consolidated":
            chosen[qe] = filing

    ordered = sorted(chosen.items(), key=lambda item: _parse_qe(item[0]), reverse=True)
    return [filing for _, filing in ordered]


def _fetch_quarters(symbol: str, limit: int = 6) -> list[dict]:
    cached = _load_cache(symbol)
    if cached and cached.get("quarters"):
        return cached["quarters"]

    filings = _select_quarter_filings(_list_filings(symbol))
    session = _session()
    quarters: list[dict] = []
    for filing in filings[:limit]:
        url = filing.get("xbrl") or ""
        if not url:
            continue
        time.sleep(0.35)
        response = session.get(url, timeout=60)
        if response.status_code == 404:
            continue
        response.raise_for_status()
        facts = _parse_period(response.content)
        quarters.append(
            {
                "qe_date": filing["qe_Date"],
                "basis": filing.get("consolidated"),
                "eps": _pick(facts, EPS_KEYS),
                "revenue": _pick(facts, REV_KEYS),
            }
        )
    if quarters:
        _save_cache(symbol, quarters)
    return quarters


def _yoy_from_quarters(quarters: list[dict]) -> tuple[float | None, float | None, float | None]:
    """Return latest EPS YoY, sales YoY, and prior-quarter EPS YoY for acceleration."""
    if len(quarters) < 5:
        return None, None, None

    latest, year_ago = quarters[0], quarters[4]
    earnings = None
    sales = None
    if latest.get("eps") is not None and year_ago.get("eps") is not None:
        base = float(year_ago["eps"])
        if base != 0:
            earnings = float(latest["eps"]) / base - 1.0
    if latest.get("revenue") is not None and year_ago.get("revenue") is not None:
        base = float(year_ago["revenue"])
        if base != 0:
            sales = float(latest["revenue"]) / base - 1.0

    prior = None
    if len(quarters) >= 6:
        prev, prev_base = quarters[1], quarters[5]
        if prev.get("eps") is not None and prev_base.get("eps") is not None:
            base = float(prev_base["eps"])
            if base != 0:
                prior = float(prev["eps"]) / base - 1.0
    return earnings, sales, prior


def from_nse(symbol: str) -> tuple[float | None, float | None, float | None]:
    """Return (earnings_yoy, sales_yoy, prior_earnings_yoy) from NSE XBRL."""
    bare = symbol.upper().removesuffix(".NS").removesuffix(".BO").strip()
    if not bare:
        return None, None, None
    quarters = _fetch_quarters(bare)
    return _yoy_from_quarters(quarters)
