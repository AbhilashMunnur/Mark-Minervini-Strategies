"""Text and CSV reports."""

from __future__ import annotations

import csv
from dataclasses import dataclass, field

from minervini.fundamentals import Fundamentals
from minervini.patterns import Setup
from minervini.sells import SellSetup
from minervini.trend import TrendTemplate


@dataclass
class StockReport:
    symbol: str
    price: float
    as_of: str
    trend: TrendTemplate
    setup: Setup | None = None
    sell: SellSetup | None = None
    fundamentals: Fundamentals | None = None
    strategies: list[str] = field(default_factory=list)
    headline: str = ""
    dollar_volume: float | None = None


def _money(value: float) -> str:
    return f"${value:,.2f}"


def _strategies(report: StockReport) -> list[str]:
    if report.setup is None or not report.setup.labels:
        return []
    return list(report.setup.labels)


def classify(report: StockReport) -> str:
    """One sentence: which strategy, if any, identified this stock."""
    names = _strategies(report)
    if report.setup and report.setup.excluded_reason:
        listed = ", ".join(names) if names else "a chart pattern"
        return (
            f"{report.symbol} matches {listed}, but it is excluded. {report.setup.excluded_reason}"
        )
    if not names:
        if report.trend.passed:
            return (
                f"{report.symbol} passed the Stage 2 Trend Template and was not identified "
                "under a buy setup. There is no VCP, cup, cheat, double bottom, flat base, or power play here."
            )
        failed = report.trend.failures()
        reason = failed[0] if failed else "the Trend Template did not pass"
        return (
            f"{report.symbol} was not identified. The Stage 2 gate failed first ({reason})."
        )
    if not report.trend.passed and "Power Play" not in names:
        return (
            f"{report.symbol} looks like {', '.join(names)}, but the Stage 2 Trend Template failed, "
            "so it is not a Minervini long setup."
        )
    joined = ", ".join(names)
    gate = "Stage 2 Trend Template passed." if report.trend.passed else "Power play does not require a mature Trend Template."
    return f"{report.symbol} was identified under {joined}. {gate}"


def classify_sell(report: StockReport) -> str:
    sell = report.sell
    if sell is None or not sell.labels:
        return f"{report.symbol} has no current sell setup."
    joined = ", ".join(sell.labels)
    return f"{report.symbol} was flagged under {joined}. Urgency: {sell.urgency}."


def _is_buy(report: StockReport) -> bool:
    names = _strategies(report)
    return bool(names) and not (report.setup and report.setup.excluded_reason) and (
        report.trend.passed or "Power Play" in names
    )


def _is_excluded_buy(report: StockReport) -> bool:
    names = _strategies(report)
    return bool(names) and bool(report.setup and report.setup.excluded_reason) and (
        report.trend.passed or "Power Play" in names
    )


def render(reports: list[StockReport], universe_note: str) -> str:
    identified = [r for r in reports if _is_buy(r)]
    excluded = [r for r in reports if _is_excluded_buy(r)]
    sells = [r for r in reports if r.sell and r.sell.labels]
    quiet = len(reports) - len(identified)

    identified.sort(key=lambda item: (not item.setup.actionable, -item.setup.quality, item.symbol))
    urgency_rank = {"sell": 0, "trim": 1, "tighten": 2}
    sells.sort(
        key=lambda item: (
            urgency_rank.get(item.sell.urgency, 9),
            -item.sell.quality,
            item.symbol,
        )
    )

    lines: list[str] = []
    lines.append("Minervini setup scanner")
    lines.append(universe_note)
    lines.append(
        "Buy setups: VCP, Cup with Handle, 3-C, Low Cheat, Double Bottom, Flat Base, Power Play."
    )
    lines.append(
        "Sell setups: Climax Top, Failed Breakout, 50-Day Breakdown, Stage 3/4 Breakdown, "
        "Trailing Give-Back, Late-Stage Base."
    )
    lines.append(
        "A buy is identified only after the Stage 2 Trend Template, except a power play leaving a quiet base."
    )
    lines.append(
        "Educational scan of published entry and exit criteria. Not a recommendation to buy or sell."
    )
    lines.append("")
    lines.append(
        f"Buy setups: {len(identified)}    Excluded buys: {len(excluded)}    "
        f"Sell setups: {len(sells)}    No buy setup: {quiet}"
    )
    lines.append("")

    if not identified:
        lines.append("No stock in this run qualified under a current entry setup.")
        lines.append("")
    else:
        lines.append("Buy setups")
        lines.append("")
    for report in identified:
        lines.extend(_block(report))
    if excluded:
        lines.append("Matched a buy pattern but excluded")
        lines.append("")
        for report in excluded:
            lines.extend(_block(report))
    if sells:
        lines.append("Sell setups")
        lines.append("")
        for report in sells:
            lines.extend(_sell_block(report))
    elif not identified and not excluded:
        lines.append("No stock in this run qualified under a current sell setup.")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def _block(report: StockReport) -> list[str]:
    setup = report.setup
    lines = [
        f"{report.symbol}  {_money(report.price)}  as of {report.as_of}",
        classify(report),
    ]
    if setup is not None and setup.labels:
        lines.append(f"Primary: {setup.primary}")
        lines.append(f"Footprint: {setup.footprint}")
        lines.append(f"Pivot: {_money(setup.pivot)}    Distance: {setup.pct_from_pivot:+.1%}")
        lines.append(f"Status: {setup.status}")
        lines.append(f"Volume: {setup.volume_note}")
        lines.append(report.trend.summary())
        for detail in setup.details:
            lines.append(f"- {detail}")
        for note in report.trend.preferred_notes:
            lines.append(f"- {note}")
        if report.fundamentals is not None:
            if "Power Play" in setup.labels:
                lines.append(f"- Fundamentals (not required for a power play): {report.fundamentals.summary}")
            else:
                lines.append(f"- {report.fundamentals.summary}")
        if report.sell and report.sell.labels:
            lines.append(
                f"- Also flagged as a sell/trim: {', '.join(report.sell.labels)} ({report.sell.urgency})."
            )
    else:
        lines.append(report.trend.summary())
        for failure in report.trend.failures():
            lines.append(f"- {failure}")
    lines.append("")
    return lines


def _sell_block(report: StockReport) -> list[str]:
    sell = report.sell
    lines = [
        f"{report.symbol}  {_money(report.price)}  as of {report.as_of}",
        classify_sell(report),
    ]
    if sell is None:
        lines.append("")
        return lines
    lines.append(f"Primary: {sell.primary}")
    lines.append(f"Urgency: {sell.urgency}")
    lines.append(f"Status: {sell.status}")
    if sell.reference_price is not None:
        lines.append(f"Reference: {_money(sell.reference_price)}")
    lines.append(report.trend.summary())
    for detail in sell.details:
        lines.append(f"- {detail}")
    if _is_buy(report) and report.setup:
        lines.append(
            f"- Note: also carries a buy label ({report.setup.primary}); resolve the conflict on the chart before acting."
        )
    lines.append("")
    return lines


def write_csv(path: str, reports: list[StockReport]) -> None:
    fields = [
        "symbol",
        "price",
        "as_of",
        "identified_under",
        "primary",
        "footprint",
        "pivot",
        "pct_from_pivot",
        "status",
        "actionable",
        "excluded_reason",
        "sell_under",
        "sell_primary",
        "sell_urgency",
        "sell_status",
        "trend_template",
        "rs_rank",
        "volume",
        "fundamentals",
        "sentence",
        "sell_sentence",
    ]
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for report in reports:
            setup = report.setup
            sell = report.sell
            names = _strategies(report)
            identified = _is_buy(report)
            writer.writerow(
                {
                    "symbol": report.symbol,
                    "price": f"{report.price:.4f}",
                    "as_of": report.as_of,
                    "identified_under": ", ".join(names) if identified else "",
                    "primary": setup.primary if setup and identified else "",
                    "footprint": setup.footprint if setup else "",
                    "pivot": f"{setup.pivot:.4f}" if setup else "",
                    "pct_from_pivot": f"{setup.pct_from_pivot:.4f}" if setup else "",
                    "status": setup.status if setup else "",
                    "actionable": setup.actionable if setup else False,
                    "excluded_reason": setup.excluded_reason if setup else "",
                    "sell_under": ", ".join(sell.labels) if sell and sell.labels else "",
                    "sell_primary": sell.primary if sell and sell.labels else "",
                    "sell_urgency": sell.urgency if sell and sell.labels else "",
                    "sell_status": sell.status if sell and sell.labels else "",
                    "trend_template": report.trend.summary(),
                    "rs_rank": "" if report.trend.rs_rank is None else report.trend.rs_rank,
                    "volume": setup.volume_note if setup else "",
                    "fundamentals": report.fundamentals.summary if report.fundamentals else "",
                    "sentence": classify(report),
                    "sell_sentence": classify_sell(report) if sell and sell.labels else "",
                }
            )
