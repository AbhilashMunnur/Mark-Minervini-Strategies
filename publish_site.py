#!/usr/bin/env python3
"""Run the India scans and write a mobile GitHub Pages site.

Writes into the output directory (default site/, CI uses docs/):

- index.html / data.json / latest.csv / buy_history.json  (Minervini)
- rsi.html / rsi_data.json                               (RSI oversold)
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from minervini.cache_frames import load_cached_frames
from minervini.report import write_csv
from minervini.rsi_scan import build_rsi_reports
from minervini.rsi_web import write_rsi_site
from minervini.universe import load_file
from minervini.web_report import write_site
from scan import scan


def _frames_for_rsi(symbols: list[str], source: str):
    """Prefer live Angel download frames via a second cache read after Minervini scan."""
    frames, spy_close = load_cached_frames(symbols)
    return frames, spy_close


def main() -> int:
    parser = argparse.ArgumentParser(description="Publish Minervini + RSI scanner site")
    parser.add_argument("--file", default="nifty1000.txt")
    parser.add_argument("--source", choices=("yahoo", "angel"), default="angel")
    parser.add_argument("--out", default="site")
    parser.add_argument("--csv", default="site/latest.csv")
    parser.add_argument("--no-fundamentals", action="store_true")
    parser.add_argument(
        "--rsi-only",
        action="store_true",
        help="Rebuild only the RSI page from the local Angel candle cache.",
    )
    args = parser.parse_args()

    symbols = load_file(args.file)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    if not args.rsi_only:
        reports = scan(
            symbols,
            with_fundamentals=not args.no_fundamentals,
            source=args.source,
        )
        universe = Path(args.file).stem.replace("_", " ").replace("-", " ")
        note = (
            f"{universe} · prices from {'Angel One' if args.source == 'angel' else 'Yahoo'} · "
            f"{len(reports)} symbols with data. Educational scan only."
        )
        html_path = write_site(
            reports,
            note,
            out,
            history_path=out / "buy_history.json",
        )
        Path(args.csv).parent.mkdir(parents=True, exist_ok=True)
        write_csv(args.csv, reports)
        print(f"Wrote {html_path}")
        print(f"Wrote {args.csv}")
        print(f"Wrote {out / 'buy_history.json'}")

    frames, spy_close = _frames_for_rsi(symbols, args.source)
    if not frames:
        print("No cached Angel frames available for RSI scan.", flush=True)
        return 1 if args.rsi_only else 0

    rsi_reports = build_rsi_reports(
        frames,
        spy_close=spy_close,
        symbols=symbols,
        with_fundamentals=not args.no_fundamentals,
        source="angel" if args.source == "angel" else "yahoo",
    )
    universe = Path(args.file).stem.replace("_", " ").replace("-", " ")
    rsi_note = (
        f"{universe} · separate lists: daily RSI < 30, weekly RSI < 35 · "
        f"SEPA earnings/sales from NSE filings · {len(frames)} symbols with data. "
        "Educational scan only."
    )
    rsi_path = write_rsi_site(rsi_reports, rsi_note, out)
    print(f"Wrote {rsi_path} ({len(rsi_reports)} RSI hits)")
    print(f"Wrote {out / 'rsi_data.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
