"""Build RSI oversold reports from daily price frames."""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from minervini.fundamentals import Fundamentals, load_fundamentals
from minervini.rsi import RsiSetup, detect_rsi
from minervini.trend import TrendTemplate, evaluate_trend, percentile_ranks, relative_strength_score


@dataclass
class RsiReport:
    symbol: str
    price: float
    as_of: str
    rsi: RsiSetup
    trend: TrendTemplate
    fundamentals: Fundamentals | None = None


def build_rsi_reports(
    frames: dict[str, pd.DataFrame],
    *,
    spy_close: pd.Series | None,
    symbols: list[str] | None = None,
    with_fundamentals: bool = True,
    source: str = "angel",
    benchmark: str = "Nifty 50",
    both_only: bool = True,
    threshold: float = 30.0,
) -> list[RsiReport]:
    requested = symbols or list(frames.keys())
    requested = list(dict.fromkeys(s.upper().removesuffix(".NS").removesuffix(".BO") for s in requested))
    scores = {}
    for symbol in requested:
        frame = frames.get(symbol)
        if frame is None or spy_close is None:
            scores[symbol] = None
        else:
            scores[symbol] = relative_strength_score(frame["Close"], spy_close)
    ranks = percentile_ranks(scores)
    universe_size = len(requested)

    reports: list[RsiReport] = []
    for symbol in requested:
        frame = frames.get(symbol)
        if frame is None:
            continue
        setup = detect_rsi(frame, threshold=threshold)
        if setup is None:
            continue
        if both_only and not setup.both_oversold:
            continue
        if not both_only and not (setup.daily_oversold or setup.weekly_oversold):
            continue
        trend = evaluate_trend(
            frame,
            spy_close=spy_close,
            rs_rank=ranks.get(symbol),
            universe_size=universe_size,
            market_name=benchmark,
        )
        fundamentals = None
        if with_fundamentals:
            yahoo_symbol = f"{symbol}.NS" if source == "angel" else symbol
            try:
                fundamentals = load_fundamentals(yahoo_symbol)
            except Exception:
                fundamentals = None
        reports.append(
            RsiReport(
                symbol=symbol,
                price=float(frame["Close"].iloc[-1]),
                as_of=frame.index[-1].strftime("%Y-%m-%d"),
                rsi=setup,
                trend=trend,
                fundamentals=fundamentals,
            )
        )
    reports.sort(
        key=lambda item: (
            0 if item.rsi.both_oversold else 1,
            item.rsi.rsi_daily,
            item.symbol,
        )
    )
    return reports
