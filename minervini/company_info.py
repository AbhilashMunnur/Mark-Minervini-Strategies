"""Short company business blurbs (Yahoo Finance summaries, cached)."""

from __future__ import annotations

import json
import re
import time
from pathlib import Path

CACHE_DIR = Path(__file__).resolve().parents[1] / ".cache" / "company_info"
CACHE_HOURS = 24 * 14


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
    if not fetched:
        return None
    try:
        age_h = (time.time() - float(fetched)) / 3600
    except (TypeError, ValueError):
        return None
    if age_h > CACHE_HOURS:
        return None
    return payload


def _write_cache(symbol: str, payload: dict) -> None:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    _cache_path(symbol).write_text(json.dumps(payload), encoding="utf-8")


def shorten_blurb(text: str, limit: int = 180) -> str:
    """Keep a short business description with products when available."""
    cleaned = re.sub(r"\s+", " ", (text or "").strip())
    if not cleaned:
        return ""
    parts = [p.strip() for p in re.split(r"(?<=[.!?])\s+", cleaned) if p.strip()]
    blurb = parts[0]
    generic = bool(
        re.search(
            r"\b(designs?|develops?|manufactures?|assembles?|engages in|provides?|offers?|operates)\b",
            blurb,
            flags=re.I,
        )
    ) and not bool(
        re.search(
            r"\b(radar|defence|defense|pharma|pharmaceutical|bank|cement|steel|software|auto|"
            r"chemical|hospital|insurance|APIs?|avionics|sonar|missile|telemetr|active pharmaceutical)\b",
            blurb,
            flags=re.I,
        )
    )
    # If the opener is generic, prefer a product/activity sentence.
    if generic and len(parts) > 1:
        second = parts[1]
        lower = second.lower()
        for prefix in (
            "the company offers ",
            "it offers ",
            "the company provides ",
            "it provides ",
            "it also provides ",
            "the company also provides ",
            "it also offers ",
        ):
            if lower.startswith(prefix):
                second = second[len(prefix) :].strip()
                if second:
                    second = second[0].upper() + second[1:]
                break
        # Lead with products when the opener is vague.
        if second:
            name_match = re.match(
                r"^(.+?)\s+(designs?|develops?|manufactures?|assembles?|engages)\b",
                blurb,
                flags=re.I,
            )
            name = name_match.group(1) if name_match else ""
            if name:
                blurb = f"{name} offers {second[0].lower() + second[1:]}"
            else:
                blurb = f"{blurb} {second}"
    elif len(blurb) < 100 and len(parts) > 1:
        blurb = f"{blurb} {parts[1]}"
    blurb = blurb.rstrip(".")
    if len(blurb) <= limit:
        return blurb
    cut = blurb[: limit - 1].rsplit(" ", 1)[0].rstrip(",;:")
    return cut + "…"


def _fetch_yahoo(symbol: str) -> dict:
    import yfinance as yf

    bare = _bare(symbol)
    ticker = yf.Ticker(f"{bare}.NS")
    info = {}
    try:
        info = ticker.info or {}
    except Exception:
        info = {}
    summary = info.get("longBusinessSummary") or ""
    return {
        "symbol": bare,
        "fetched_at": time.time(),
        "name": info.get("longName") or info.get("shortName") or "",
        "summary": summary,
        "blurb": shorten_blurb(summary),
        "yahoo_industry": info.get("industry") or "",
        "yahoo_sector": info.get("sector") or "",
    }


def get_company_blurb(symbol: str, *, refresh: bool = False) -> str:
    bare = _bare(symbol)
    if not refresh:
        cached = _read_cache(bare)
        if cached and cached.get("blurb"):
            return str(cached["blurb"])
    try:
        payload = _fetch_yahoo(bare)
    except Exception:
        return ""
    if payload.get("blurb"):
        _write_cache(bare, payload)
        return str(payload["blurb"])
    # Cache empty miss briefly so we don't hammer Yahoo.
    _write_cache(
        bare,
        {
            "symbol": bare,
            "fetched_at": time.time(),
            "name": payload.get("name") or "",
            "summary": "",
            "blurb": "",
        },
    )
    return ""


def load_blurbs(symbols: list[str], *, sleep_s: float = 0.15) -> dict[str, str]:
    out: dict[str, str] = {}
    unique = list(dict.fromkeys(_bare(s) for s in symbols if s))
    for index, symbol in enumerate(unique, start=1):
        cached = _read_cache(symbol)
        if cached and "blurb" in cached:
            out[symbol] = str(cached.get("blurb") or "")
            continue
        out[symbol] = get_company_blurb(symbol, refresh=True)
        if index % 25 == 0:
            print(f"  company blurbs {index}/{len(unique)}", flush=True)
        time.sleep(sleep_s)
    return out
