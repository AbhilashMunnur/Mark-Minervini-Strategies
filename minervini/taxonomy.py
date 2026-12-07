"""Sector and market-cap tags from NSE index constituent files."""

from __future__ import annotations

import csv
import io
import json
import time
from pathlib import Path

import requests

CACHE_DIR = Path(__file__).resolve().parents[1] / ".cache" / "taxonomy"
CACHE_PATH = CACHE_DIR / "symbol_taxonomy.json"
CACHE_HOURS = 24 * 7

NIFTY1000_CSV = "https://www.niftyindices.com/IndexConstituent/ind_nifty1000_list.csv"
INDEX_CSVS = {
    "large": "https://nsearchives.nseindia.com/content/indices/ind_nifty100list.csv",
    "mid": "https://nsearchives.nseindia.com/content/indices/ind_niftymidcap150list.csv",
    "small": "https://nsearchives.nseindia.com/content/indices/ind_niftysmallcap250list.csv",
    "micro": "https://nsearchives.nseindia.com/content/indices/ind_niftymicrocap250_list.csv",
}

INDUSTRY_SHORT = {
    "Automobile and Auto Components": "Auto",
    "Capital Goods": "Capital Goods",
    "Chemicals": "Chemicals",
    "Construction": "Construction",
    "Construction Materials": "Cement",
    "Consumer Durables": "Consumer Durables",
    "Consumer Services": "Consumer Services",
    "Diversified": "Diversified",
    "Fast Moving Consumer Goods": "FMCG",
    "Financial Services": "Finance",
    "Forest Materials": "Forest",
    "Healthcare": "Healthcare",
    "Information Technology": "IT",
    "Media, Entertainment & Publication": "Media",
    "Metals & Mining": "Metals",
    "Oil, Gas & Consumable Fuels": "Oil & Gas",
    "Power": "Power",
    "Realty": "Realty",
    "Services": "Services",
    "Telecommunication": "Telecom",
    "Textiles": "Textiles",
    "Utilities": "Utilities",
}

_SESSION: requests.Session | None = None
_TAXONOMY: dict[str, dict[str, str]] | None = None


def _session() -> requests.Session:
    global _SESSION
    if _SESSION is not None:
        return _SESSION
    session = requests.Session()
    session.headers.update(
        {
            "User-Agent": (
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
            ),
            "Accept": "*/*",
        }
    )
    _SESSION = session
    return session


def _bare(symbol: str) -> str:
    return symbol.upper().strip().removesuffix(".NS").removesuffix(".BO")


def _get_csv(url: str, *, referer: str | None = None) -> list[dict[str, str]]:
    session = _session()
    headers = {}
    if referer:
        headers["Referer"] = referer
        session.get(referer, timeout=30)
    response = session.get(url, timeout=60, headers=headers)
    response.raise_for_status()
    return list(csv.DictReader(io.StringIO(response.text)))


def _symbols_from_index(url: str) -> set[str]:
    rows = _get_csv(url)
    return {
        (row.get("Symbol") or "").strip().upper()
        for row in rows
        if (row.get("Symbol") or "").strip()
    }


def _short_sector(industry: str, company: str) -> str:
    industry = (industry or "").strip()
    company = (company or "").strip()
    base = INDUSTRY_SHORT.get(industry, industry or "Unknown")
    if industry != "Financial Services":
        return base
    upper = company.upper()
    if "BANK" in upper:
        return "Bank"
    if "INSURANCE" in upper or upper.endswith(" LIFE") or " LIFE " in upper:
        return "Insurance"
    if "ASSET MANAGEMENT" in upper or " AMC" in upper:
        return "AMC"
    return "Finance"


def _cap_for(symbol: str, buckets: dict[str, set[str]]) -> str:
    if symbol in buckets["large"]:
        return "Large Cap"
    if symbol in buckets["mid"]:
        return "Mid Cap"
    if symbol in buckets["small"]:
        return "Small Cap"
    if symbol in buckets["micro"]:
        return "Micro Cap"
    # Remaining Nifty 1000 names sit below the official Microcap 250 cut.
    return "Micro Cap"


def _load_fresh() -> dict[str, dict[str, str]]:
    nifty1000 = _get_csv(
        NIFTY1000_CSV,
        referer="https://www.niftyindices.com/indices/equity/broad-based-indices/nifty-1000",
    )
    buckets = {name: _symbols_from_index(url) for name, url in INDEX_CSVS.items()}
    out: dict[str, dict[str, str]] = {}
    for row in nifty1000:
        symbol = (row.get("Symbol") or "").strip().upper()
        if not symbol:
            continue
        company = (row.get("Company Name") or "").strip()
        industry = (row.get("Industry") or "").strip()
        out[symbol] = {
            "sector": _short_sector(industry, company),
            "industry": industry or "Unknown",
            "cap": _cap_for(symbol, buckets),
            "company": company,
        }
    # Also tag any index members missing from the 1000 file.
    for cap_name, members in buckets.items():
        label = {
            "large": "Large Cap",
            "mid": "Mid Cap",
            "small": "Small Cap",
            "micro": "Micro Cap",
        }[cap_name]
        for symbol in members:
            if symbol in out:
                continue
            out[symbol] = {
                "sector": "Unknown",
                "industry": "Unknown",
                "cap": label,
                "company": "",
            }
    return out


def _read_cache() -> dict[str, dict[str, str]] | None:
    if not CACHE_PATH.exists():
        return None
    try:
        payload = json.loads(CACHE_PATH.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None
    fetched = payload.get("fetched_at")
    mapping = payload.get("symbols")
    if not fetched or not isinstance(mapping, dict):
        return None
    try:
        age_h = (time.time() - float(fetched)) / 3600
    except (TypeError, ValueError):
        return None
    if age_h > CACHE_HOURS:
        return None
    return {str(k).upper(): v for k, v in mapping.items() if isinstance(v, dict)}


def _write_cache(mapping: dict[str, dict[str, str]]) -> None:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    payload = {"fetched_at": time.time(), "symbols": mapping}
    CACHE_PATH.write_text(json.dumps(payload), encoding="utf-8")


def load_taxonomy(*, force: bool = False) -> dict[str, dict[str, str]]:
    global _TAXONOMY
    if _TAXONOMY is not None and not force:
        return _TAXONOMY
    if not force:
        cached = _read_cache()
        if cached:
            _TAXONOMY = cached
            return cached
    mapping = _load_fresh()
    _write_cache(mapping)
    _TAXONOMY = mapping
    return mapping


def classify_symbol(symbol: str) -> dict[str, str]:
    taxonomy = load_taxonomy()
    meta = taxonomy.get(_bare(symbol))
    if meta:
        return {
            "company": meta.get("company") or "",
            "sector": meta.get("sector") or "Unknown",
            "industry": meta.get("industry") or "Unknown",
            "cap": meta.get("cap") or "Other",
        }
    return {
        "company": "",
        "sector": "Unknown",
        "industry": "Unknown",
        "cap": "Other",
    }
