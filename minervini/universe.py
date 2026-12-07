"""Symbol lists for a scan."""

from __future__ import annotations

SAMPLE = (
    "AAPL",
    "MSFT",
    "NVDA",
    "AMZN",
    "META",
    "GOOGL",
    "AVGO",
    "TSLA",
    "LLY",
    "JPM",
    "V",
    "MA",
    "COST",
    "NFLX",
    "AMD",
    "CRM",
    "BAC",
    "XOM",
    "CAT",
    "WMT",
)


def _wiki_table(url: str, column: str) -> list[str]:
    import urllib.request
    from io import StringIO

    import pandas as pd

    request = urllib.request.Request(
        url,
        headers={"User-Agent": "Mozilla/5.0 (compatible; minervini-scanner/1.0)"},
    )
    html = urllib.request.urlopen(request, timeout=30).read().decode("utf-8", "replace")
    tables = pd.read_html(StringIO(html))
    for table in tables:
        columns = {str(col).strip().lower(): col for col in table.columns}
        if column.lower() in columns:
            series = table[columns[column.lower()]].astype(str)
            symbols = []
            for raw in series:
                symbol = raw.strip().upper().replace(".", "-")
                if symbol and symbol != "NAN" and symbol.isascii():
                    symbols.append(symbol.split()[0])
            if len(symbols) >= 25:
                return symbols
    raise RuntimeError(f"could not find a {column} column at {url}")


def _nasdaq100() -> list[str]:
    import json
    import shutil
    import subprocess

    url = "https://api.nasdaq.com/api/quote/list-type/nasdaq100"
    if shutil.which("curl"):
        raw = subprocess.check_output(
            [
                "curl",
                "-sS",
                "-m",
                "25",
                "-A",
                "Mozilla/5.0",
                "-H",
                "Accept: application/json",
                url,
            ],
            text=True,
        )
        payload = json.loads(raw)
    else:
        import urllib.request

        request = urllib.request.Request(
            url,
            headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"},
        )
        payload = json.loads(urllib.request.urlopen(request, timeout=25).read().decode("utf-8"))
    rows = payload["data"]["data"]["rows"]
    symbols = []
    for row in rows:
        symbol = str(row.get("symbol", "")).strip().upper().replace(".", "-")
        if symbol and symbol.isascii() and len(symbol) <= 6:
            symbols.append(symbol)
    if len(symbols) < 90:
        raise RuntimeError("Nasdaq-100 list came back short")
    return list(dict.fromkeys(symbols))


def load_preset(name: str) -> list[str]:
    key = name.lower().strip()
    if key == "sample":
        return list(SAMPLE)
    if key in {"nasdaq100", "ndx", "qqq"}:
        return _nasdaq100()
    if key in {"sp500", "spy", "s&p500"}:
        return _wiki_table(
            "https://en.wikipedia.org/wiki/List_of_S%26P_500_companies",
            "symbol",
        )
    raise ValueError(f"unknown preset {name!r}")


_EXCHANGE_SUFFIXES = (".NS", ".BO", ".L", ".TO", ".AX", ".HK", ".SI", ".T", ".KS", ".TW")


def _normalize_symbol(token: str) -> str:
    symbol = token.strip().upper()
    if symbol.endswith(_EXCHANGE_SUFFIXES):
        return symbol
    # Yahoo uses a hyphen for US share classes, as in BRK.B -> BRK-B.
    return symbol.replace(".", "-")


def load_file(path: str) -> list[str]:
    symbols: list[str] = []
    with open(path, encoding="utf-8") as handle:
        for line in handle:
            text = line.split("#", 1)[0].strip()
            if not text:
                continue
            for token in text.replace(",", " ").split():
                symbols.append(_normalize_symbol(token))
    return symbols
