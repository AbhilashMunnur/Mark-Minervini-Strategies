#!/usr/bin/env python3
"""Scan stocks and name the Minervini setup that identified each one.

Examples
--------
  python scan.py
  python scan.py NVDA AAPL MELI
  python scan.py --preset nasdaq100 --only-setups
  python scan.py --file tickers.txt --csv results.csv
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from minervini.fundamentals import load_fundamentals
from minervini.patterns import detect_setup
from minervini.report import StockReport, render, write_csv
from minervini.sells import detect_sell
from minervini.trend import evaluate_trend, percentile_ranks, relative_strength_score
from minervini.universe import load_file, load_preset


def _flatten(frame: pd.DataFrame, symbol: str) -> pd.DataFrame | None:
    if frame is None or frame.empty:
        return None
    if isinstance(frame.columns, pd.MultiIndex):
        if symbol not in frame.columns.get_level_values(0):
            return None
        out = frame[symbol].copy()
    else:
        out = frame.copy()
    wanted = [col for col in ("Open", "High", "Low", "Close", "Volume") if col in out.columns]
    if len(wanted) < 5:
        return None
    out = out[wanted].dropna(subset=["Close"])
    out.index = pd.to_datetime(out.index)
    if getattr(out.index, "tz", None) is not None:
        out.index = out.index.tz_localize(None)
    return out.sort_index()


def download(symbols: list[str], period: str) -> dict[str, pd.DataFrame]:
    import yfinance as yf

    unique = list(dict.fromkeys(symbols))
    frames: dict[str, pd.DataFrame] = {}
    batch_size = 40
    batches = [unique[i : i + batch_size] for i in range(0, len(unique), batch_size)]
    for batch_number, chunk in enumerate(batches, start=1):
        if len(batches) > 1:
            print(f"  batch {batch_number}/{len(batches)} ({len(chunk)} symbols)", flush=True)
        try:
            raw = yf.download(
                chunk,
                period=period,
                auto_adjust=True,
                group_by="ticker",
                threads=True,
                progress=False,
            )
        except Exception as exc:
            print(f"  batch {batch_number} failed: {exc}", flush=True)
            continue
        if len(chunk) == 1:
            flat = _flatten(raw, chunk[0])
            if flat is not None and len(flat) >= 40:
                frames[chunk[0]] = flat
            continue
        for symbol in chunk:
            flat = _flatten(raw, symbol)
            if flat is not None and len(flat) >= 40:
                frames[symbol] = flat
    return frames


def _bare_nse(symbol: str) -> str:
    return symbol.upper().strip().removesuffix(".NS").removesuffix(".BO")


def _download_angel(symbols: list[str]) -> tuple[dict[str, pd.DataFrame], pd.Series | None]:
    from minervini.angel_candles import AngelCandles

    client = AngelCandles()
    frames: dict[str, pd.DataFrame] = {}
    try:
        print(f"Angel One daily candles for {len(symbols)} NSE symbols...", flush=True)
        nifty = client.nifty_history()
        for index, symbol in enumerate(symbols, start=1):
            bare = _bare_nse(symbol)
            print(f"  {index}/{len(symbols)} {bare}", flush=True)
            try:
                frame = client.symbol_history(bare)
            except Exception as exc:
                print(f"  skip {bare}: {exc}", flush=True)
                continue
            if frame is not None and len(frame) >= 40:
                frames[bare] = frame
            else:
                print(f"  skip {bare}: no Angel candle history", flush=True)
    finally:
        client.close()
    return frames, None if nifty is None else nifty["Close"]


def scan(
    symbols: list[str],
    period: str = "5y",
    with_fundamentals: bool = True,
    benchmark: str = "SPY",
    source: str = "yahoo",
) -> list[StockReport]:
    requested = list(dict.fromkeys(s.upper().strip() for s in symbols if s.strip()))
    if source == "angel":
        requested = list(dict.fromkeys(_bare_nse(symbol) for symbol in requested if _bare_nse(symbol) != "NIFTY"))
        benchmark = "Nifty 50"
        frames, spy_close = _download_angel(requested)
    else:
        benchmark = benchmark.upper().strip()
        requested = [symbol for symbol in requested if symbol != benchmark]
        print(f"Downloading {len(requested) + 1} symbols ({period}), benchmark {benchmark}...", flush=True)
        frames = download(requested + [benchmark], period)
        spy = frames.get(benchmark)
        spy_close = None if spy is None else spy["Close"]
    if spy_close is None:
        print(f"{benchmark} history did not download. Relative strength will fail closed.", flush=True)

    scores = {}
    for symbol in requested:
        frame = frames.get(symbol)
        if frame is None or spy_close is None:
            scores[symbol] = None
        else:
            scores[symbol] = relative_strength_score(frame["Close"], spy_close)
    ranks = percentile_ranks(scores)
    universe_size = len(requested)

    reports: list[StockReport] = []
    for index, symbol in enumerate(requested, start=1):
        frame = frames.get(symbol)
        if frame is None:
            print(f"  skip {symbol}: no price history", flush=True)
            continue
        print(f"  {index}/{len(requested)} {symbol}", flush=True)
        trend = evaluate_trend(
            frame,
            spy_close=spy_close,
            rs_rank=ranks.get(symbol),
            universe_size=universe_size,
            market_name=benchmark,
        )
        setup = detect_setup(frame)
        sell = detect_sell(frame, spy_close=spy_close)
        fundamentals = None
        buy_candidate = setup is not None and (trend.passed or "Power Play" in setup.labels)
        sell_candidate = sell is not None and bool(sell.labels)
        if with_fundamentals and (buy_candidate or sell_candidate):
            yahoo_symbol = f"{symbol}.NS" if source == "angel" else symbol
            fundamentals = load_fundamentals(yahoo_symbol)
        as_of = frame.index[-1].strftime("%Y-%m-%d")
        price = float(frame["Close"].iloc[-1])
        dollar = None
        if len(frame) >= 50:
            dollar = float((frame["Close"].iloc[-50:] * frame["Volume"].iloc[-50:]).mean())
        reports.append(
            StockReport(
                symbol=symbol,
                price=price,
                as_of=as_of,
                trend=trend,
                setup=setup,
                sell=sell,
                fundamentals=fundamentals,
                dollar_volume=dollar,
            )
        )
    return reports


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Find which Mark Minervini buy or sell setup, if any, identifies each stock."
    )
    parser.add_argument("symbols", nargs="*", help="Tickers to scan. Defaults to a 20-stock sample.")
    parser.add_argument(
        "--preset",
        choices=("sample", "nasdaq100", "sp500"),
        help="Scan a built-in list instead of the tickers on the command line.",
    )
    parser.add_argument("--file", help="Text file of tickers, one per line or separated by commas.")
    parser.add_argument("--period", default="5y", help="Price history to download. Default: 5y.")
    parser.add_argument(
        "--benchmark",
        default="SPY",
        help="Yahoo series for the relative-strength line. Ignored when --source angel, which uses Nifty 50.",
    )
    parser.add_argument(
        "--source",
        choices=("yahoo", "angel"),
        default="yahoo",
        help="Price source. angel uses the Angel One candles from the OI with stocks login.",
    )
    parser.add_argument("--csv", help="Also write a CSV report to this path.")
    parser.add_argument(
        "--only-setups",
        action="store_true",
        help="Print only buy and sell setups (and excluded buys). This is the default for lists of 30 or more.",
    )
    parser.add_argument(
        "--sells-only",
        action="store_true",
        help="Print only the sell / profit-taking section.",
    )
    parser.add_argument(
        "--show-all",
        action="store_true",
        help="Also print a one-line reason for every stock that was not identified.",
    )
    parser.add_argument(
        "--no-fundamentals",
        action="store_true",
        help="Skip the earnings and sales check.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    if args.file:
        symbols = load_file(args.file)
        source = f"File {args.file}"
    elif args.preset:
        symbols = load_preset(args.preset)
        source = f"Preset {args.preset}"
    elif args.symbols:
        symbols = [s.upper() for s in args.symbols]
        source = "Tickers on the command line"
    else:
        symbols = load_preset("sample")
        source = "Default sample of 20 liquid stocks. Pass tickers, --file, or --preset nasdaq100."

    reports = scan(
        symbols,
        period=args.period,
        with_fundamentals=not args.no_fundamentals,
        benchmark=args.benchmark,
        source=args.source,
    )
    show_all = args.show_all or (not args.only_setups and len(symbols) < 30)
    note = (
        f"{source}. Prices from {'Angel One daily candles' if args.source == 'angel' else 'Yahoo Finance'}. "
        f"{len(reports)} symbols with data. "
        f"RS rank is a 1-99 percentile inside this run when the list has at least 30 names; "
        f"smaller lists are compared with {'Nifty 50' if args.source == 'angel' else args.benchmark.upper()} instead. "
        "IBD's published RS Rating is not used."
    )
    text = render(reports, note)
    if getattr(args, "sells_only", False):
        marker = "Sell setups\n"
        idx = text.find(marker)
        if idx >= 0:
            header = "\n".join(text.splitlines()[:8]) + "\n\n"
            text = header + text[idx:]
        else:
            text = text.split("Buy setups")[0] + "Sell setups\n\nNo stock in this run qualified under a current sell setup.\n"
    if show_all and not getattr(args, "sells_only", False):
        from minervini.report import classify

        extras = []
        for report in reports:
            names = report.setup.labels if report.setup else []
            kept = bool(names) and not (report.setup and report.setup.excluded_reason) and (
                report.trend.passed or (report.setup and "Power Play" in report.setup.labels)
            )
            excluded = bool(report.setup and report.setup.excluded_reason and names)
            has_sell = bool(report.sell and report.sell.labels)
            if not kept and not excluded and not has_sell:
                extras.append(classify(report))
        if extras:
            text += "\nNot identified\n\n" + "\n".join(extras) + "\n"
    sys.stdout.write(text)
    if args.csv:
        write_csv(args.csv, reports)
        print(f"Wrote {args.csv}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
