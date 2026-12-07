#!/usr/bin/env python3
"""Run the India scan and write a mobile GitHub Pages site.

Writes into the output directory (default site/, CI uses docs/):

- index.html
- data.json
- latest.csv (via --csv)
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from minervini.report import write_csv
from minervini.universe import load_file
from minervini.web_report import write_site
from scan import scan


def main() -> int:
    parser = argparse.ArgumentParser(description="Publish Minervini scanner site")
    parser.add_argument("--file", default="nifty500.txt")
    parser.add_argument("--source", choices=("yahoo", "angel"), default="angel")
    parser.add_argument("--out", default="site")
    parser.add_argument("--csv", default="site/latest.csv")
    parser.add_argument("--no-fundamentals", action="store_true")
    args = parser.parse_args()

    symbols = load_file(args.file)
    reports = scan(
        symbols,
        with_fundamentals=not args.no_fundamentals,
        source=args.source,
    )
    note = (
        f"Nifty 500 · prices from {'Angel One' if args.source == 'angel' else 'Yahoo'} · "
        f"{len(reports)} symbols with data. Educational scan only."
    )
    out = Path(args.out)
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
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
