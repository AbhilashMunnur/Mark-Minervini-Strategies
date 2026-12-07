"""Exit / profit-taking setups from Minervini's published sell rules.

These are chart-based sells for names that already look like they should be
cut or trimmed. They do not need a recorded entry price:

- Climax top: exhaustion after a fast extension — sell into strength
- Failed breakout: cleared a pivot, then fell back into the base
- 50-day breakdown: decisive close under the 50-day after a Stage 2 run
- Stage 3/4 breakdown: Trend Template destroyed; distribution
- Late-stage base: base 5+ — reduce, do not treat as a fresh buy
- Trailing give-back: large open profit, then a hard break of the 10-day
  or a deep pullback into the 50-day

Urgency is sell (get out), trim (take partials into strength), or tighten
(raise the stop / watch closely). Educational rules, not advice.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from minervini.patterns import count_bases, to_weekly


SELL_ORDER = (
    "Stage 3/4 Breakdown",
    "Failed Breakout",
    "50-Day Breakdown",
    "Climax Top",
    "Trailing Give-Back",
    "Late-Stage Base",
)


@dataclass
class SellSetup:
    labels: list[str]
    primary: str
    urgency: str
    status: str
    actionable: bool
    quality: float
    details: list[str] = field(default_factory=list)
    reference_price: float | None = None

    @property
    def identified(self) -> bool:
        return bool(self.labels)


def _sma(series: pd.Series, window: int) -> pd.Series:
    return series.rolling(window, min_periods=window).mean()


def _avg_range(daily: pd.DataFrame, window: int = 20) -> float:
    span = (daily["High"] - daily["Low"]).astype(float)
    if len(span) < window:
        return float(span.mean()) if len(span) else 0.0
    return float(span.iloc[-window:].mean())


def _stage34(daily: pd.DataFrame) -> tuple[bool, list[str]]:
    close = daily["Close"].astype(float)
    if len(close) < 200:
        return False, []
    s50 = _sma(close, 50)
    s150 = _sma(close, 150)
    s200 = _sma(close, 200)
    price = float(close.iloc[-1])
    v50, v150, v200 = float(s50.iloc[-1]), float(s150.iloc[-1]), float(s200.iloc[-1])
    prev200 = float(s200.iloc[-22]) if len(s200) >= 22 else v200
    notes: list[str] = []
    below_long = price < v150 and price < v200
    stacked_wrong = v50 < v150 < v200
    long_falling = v200 < prev200 and price < v200
    # Only flag names that recently looked like Stage 2. Listing every weak
    # stock under its 200-day is not a Minervini exit scan.
    lookback = min(126, len(close) - 1)
    recent_close = close.iloc[-lookback:]
    recent_150 = s150.iloc[-lookback:]
    recent_200 = s200.iloc[-lookback:]
    above_both = (recent_close > recent_150) & (recent_close > recent_200)
    recently_stage2 = int(above_both.sum())
    if recently_stage2 < 20:
        return False, []
    # Fresh failure only: was above both averages inside the last 15 sessions.
    fresh = bool(above_both.iloc[-15:].any()) if len(above_both) >= 15 else bool(above_both.any())
    if not fresh:
        return False, []
    if below_long:
        notes.append(
            f"Price {price:.2f} is under the 150-day ({v150:.2f}) and 200-day ({v200:.2f})."
        )
    if stacked_wrong:
        notes.append("The 50-day is under the 150-day, which is under the 200-day.")
    if long_falling:
        notes.append("The 200-day is declining and price is below it.")
    hit = below_long or (stacked_wrong and price < v50) or long_falling
    if not hit:
        return False, []
    notes.append(
        f"It spent {recently_stage2} of the last {lookback} sessions above the 150- and 200-day, "
        "and lost that Stage 2 structure within the last 3 weeks."
    )
    return True, notes


def _failed_breakout(daily: pd.DataFrame) -> tuple[bool, list[str], float | None]:
    if len(daily) < 40:
        return False, [], None
    close = daily["Close"].astype(float)
    high = daily["High"].astype(float)
    low = daily["Low"].astype(float)
    volume = daily["Volume"].astype(float)
    # Pivot proxy: highest close from 25 to 6 bars ago (left side of a recent break).
    left = close.iloc[-25:-5]
    if left.empty:
        return False, [], None
    pivot = float(left.max())
    # Look for a clear break above the pivot in the last 5 bars, then a close back below.
    recent = close.iloc[-5:]
    cleared = bool((recent > pivot * 1.01).any())
    now = float(close.iloc[-1])
    if not cleared or now >= pivot * 0.995:
        return False, [], None
    vol_avg = float(volume.iloc[-50:].mean()) if len(volume) >= 50 else float(volume.mean())
    fail_vol = float(volume.iloc[-1])
    above_days = [i for i, px in enumerate(recent.to_numpy()) if float(px) > pivot * 1.01]
    undercut = False
    if above_days:
        first = len(close) - 5 + above_days[0]
        undercut = float(low.iloc[-1]) < float(low.iloc[first])
    # Require volume on the failure or an undercut of the breakout bar.
    if not undercut and not (vol_avg > 0 and fail_vol >= vol_avg * 0.9):
        return False, [], None
    notes = [
        f"Cleared a {pivot:.2f} pivot in the last week, then closed back at {now:.2f}.",
        "A failed breakout is sold; he does not average down into the base.",
    ]
    if vol_avg > 0 and fail_vol >= vol_avg:
        notes.append("The failure day carried at least average volume.")
    if undercut:
        notes.append("Price undercut the breakout bar's low.")
    return True, notes, pivot


def _fifty_day_breakdown(daily: pd.DataFrame) -> tuple[bool, list[str], float | None]:
    close = daily["Close"].astype(float)
    volume = daily["Volume"].astype(float)
    if len(close) < 80:
        return False, [], None
    s50 = _sma(close, 50)
    price = float(close.iloc[-1])
    ma = float(s50.iloc[-1])
    if not (price < ma):
        return False, [], None
    # Was living above the 50-day recently.
    above = (close.iloc[-30:-1] > s50.iloc[-30:-1]).mean()
    if above < 0.70:
        return False, [], None
    # Extension before the break, or a decisive volume break.
    max_ext = float((close.iloc[-40:] / s50.iloc[-40:] - 1.0).max())
    vol_avg = float(volume.iloc[-50:].mean())
    vol_ratio = float(volume.iloc[-1]) / vol_avg if vol_avg else 0.0
    closes_below = int((close.iloc[-3:] < s50.iloc[-3:]).sum())
    decisive = max_ext >= 0.12 or vol_ratio >= 1.2 or closes_below >= 2
    if not decisive:
        return False, [], None
    notes = [
        f"Closed {price:.2f} under the 50-day ({ma:.2f}) after spending most of the last month above it.",
    ]
    if max_ext >= 0.15:
        notes.append(
            f"It had been as much as {max_ext:.0%} above the 50-day before the break."
        )
    if vol_ratio >= 1.2:
        notes.append(f"The break printed on {vol_ratio:.1f}x the 50-day average volume.")
    if closes_below >= 2:
        notes.append(f"{closes_below} of the last 3 closes are under the 50-day.")
    notes.append("A clear 50-day violation after a run is a standard sell / tighten trigger.")
    return True, notes, ma


def _climax_top(daily: pd.DataFrame) -> tuple[bool, list[str], float | None]:
    if len(daily) < 60:
        return False, [], None
    close = daily["Close"].astype(float)
    high = daily["High"].astype(float)
    low = daily["Low"].astype(float)
    open_ = daily["Open"].astype(float)
    volume = daily["Volume"].astype(float)
    s50 = _sma(close, 50)
    price = float(close.iloc[-1])
    ma50 = float(s50.iloc[-1])
    if ma50 <= 0:
        return False, [], None
    ext = price / ma50 - 1.0
    gain_15 = float(close.iloc[-1] / close.iloc[-16] - 1.0) if len(close) >= 16 else 0.0
    gain_5 = float(close.iloc[-1] / close.iloc[-6] - 1.0) if len(close) >= 6 else 0.0
    low_52 = float(close.iloc[-252:].min()) if len(close) >= 252 else float(close.min())
    above_low = price / low_52 - 1.0 if low_52 > 0 else 0.0
    extended = ext >= 0.25 or above_low >= 1.0 or gain_15 >= 0.25
    if not extended:
        return False, [], None

    avg_range = _avg_range(daily, 20)
    vol_avg = float(volume.iloc[-50:].mean()) if len(volume) >= 50 else float(volume.mean())
    if avg_range <= 0 or vol_avg <= 0:
        return False, [], None

    climax_notes: list[str] = []
    climax_bar = None
    # Scan the last 5 sessions for an exhaustion print.
    for offset in range(1, 6):
        i = -offset
        bar_range = float(high.iloc[i] - low.iloc[i])
        vol_ratio = float(volume.iloc[i]) / vol_avg
        if bar_range < 1.8 * avg_range or vol_ratio < 1.8:
            continue
        o, h, l, c = float(open_.iloc[i]), float(high.iloc[i]), float(low.iloc[i]), float(close.iloc[i])
        span = h - l if h > l else 1e-9
        close_pos = (c - l) / span
        gap = (o / float(close.iloc[i - 1]) - 1.0) if len(close) >= -i + 1 else 0.0
        wide_up = c > o and bar_range >= 2.2 * avg_range and vol_ratio >= 2.0
        reversal = close_pos <= 0.35 and vol_ratio >= 1.8
        gap_exhaust = gap >= 0.03 and vol_ratio >= 2.0 and close_pos <= 0.55
        if not (wide_up or reversal or gap_exhaust):
            continue
        climax_bar = float(h)
        day = daily.index[i]
        day_s = day.strftime("%Y-%m-%d") if hasattr(day, "strftime") else str(day)[:10]
        climax_notes.append(
            f"Exhaustion bar on {day_s}: range {bar_range / avg_range:.1f}x normal, "
            f"volume {vol_ratio:.1f}x the 50-day average."
        )
        if gap_exhaust:
            climax_notes.append(f"Opened on a {gap:.0%} gap, then failed to hold the highs.")
        if reversal:
            climax_notes.append("Closed in the lower third of the bar after the surge.")
        if wide_up and gain_5 >= 0.08:
            climax_notes.append(
                f"Straight-up thrust of {gain_5:.0%} in a week into the climax — sell into that strength."
            )
        break

    if not climax_notes:
        # Parabolic extension without a classic climax bar still gets a trim flag.
        if ext >= 0.40 and gain_15 >= 0.30:
            climax_notes.append(
                f"Price is {ext:.0%} above the 50-day after a {gain_15:.0%} 3-week run — "
                "climax territory even without a single exhaustion print."
            )
            climax_bar = float(high.iloc[-5:].max())
        else:
            return False, [], None

    climax_notes.insert(
        0,
        f"Extended: {ext:.0%} above the 50-day"
        + (f", {above_low:.0%} above the 52-week low" if above_low >= 1.0 else "")
        + ".",
    )
    climax_notes.append("Climax tops are sold into strength, often with partial profits first.")
    return True, climax_notes, climax_bar


def _trailing_giveback(daily: pd.DataFrame) -> tuple[bool, list[str], float | None]:
    close = daily["Close"].astype(float)
    if len(close) < 80:
        return False, [], None
    s10 = _sma(close, 10)
    s50 = _sma(close, 50)
    price = float(close.iloc[-1])
    ma10 = float(s10.iloc[-1])
    ma50 = float(s50.iloc[-1])
    if ma50 <= 0:
        return False, [], None
    # Need a real open-profit profile first.
    peak = float(close.iloc[-60:].max())
    peak_ext = peak / ma50 - 1.0
    gain_from_trough = peak / float(close.iloc[-60:].min()) - 1.0
    if peak_ext < 0.20 and gain_from_trough < 0.35:
        return False, [], None
    giveback = peak / price - 1.0 if price > 0 else 0.0
    broke_10 = price < ma10 and float(close.iloc[-2]) >= float(s10.iloc[-2])
    into_50 = price <= ma50 * 1.03 and peak_ext >= 0.25 and giveback >= 0.08
    if not (broke_10 or into_50):
        return False, [], None
    notes = [
        f"Had run as much as {peak_ext:.0%} above the 50-day; now giving back {giveback:.0%} from the swing high.",
    ]
    if broke_10:
        notes.append(f"Closed under the 10-day ({ma10:.2f}) after riding it higher.")
    if into_50:
        notes.append(f"Price has pulled back into the 50-day zone ({ma50:.2f}).")
    notes.append("After a large gain, a hard break of the short trend is where he tightens or banks profits.")
    return True, notes, ma10 if broke_10 else ma50


def _late_stage(daily: pd.DataFrame) -> tuple[bool, list[str], int]:
    weekly = to_weekly(daily)
    if len(weekly) < 40:
        return False, [], 0
    bases, _ = count_bases(weekly)
    if bases < 5:
        return False, [], bases
    notes = [
        f"Base count is {bases}. Bases 5 and 6 are where he looks to sell or sharply reduce, not to buy.",
        "Late-stage advances fail more often; treat this as a trim / exit warning.",
    ]
    return True, notes, bases


def detect_sell(
    daily: pd.DataFrame,
    spy_close: pd.Series | None = None,
) -> SellSetup | None:
    """Return the strongest current sell / trim setup, if any."""
    if daily is None or len(daily) < 40:
        return None
    frame = daily[["Open", "High", "Low", "Close", "Volume"]].astype(float).copy()
    frame.index = pd.to_datetime(frame.index)
    if getattr(frame.index, "tz", None) is not None:
        frame.index = frame.index.tz_localize(None)

    labels: list[str] = []
    details: list[str] = []
    refs: dict[str, float | None] = {}
    urgencies: dict[str, str] = {}

    hit, notes = _stage34(frame)
    if hit:
        labels.append("Stage 3/4 Breakdown")
        details.extend(notes)
        urgencies["Stage 3/4 Breakdown"] = "sell"
        refs["Stage 3/4 Breakdown"] = float(frame["Close"].iloc[-1])

    hit, notes, ref = _failed_breakout(frame)
    if hit:
        labels.append("Failed Breakout")
        details.extend(notes)
        urgencies["Failed Breakout"] = "sell"
        refs["Failed Breakout"] = ref

    hit, notes, ref = _fifty_day_breakdown(frame)
    if hit:
        labels.append("50-Day Breakdown")
        details.extend(notes)
        urgencies["50-Day Breakdown"] = "sell"
        refs["50-Day Breakdown"] = ref

    hit, notes, ref = _climax_top(frame)
    if hit:
        labels.append("Climax Top")
        details.extend(notes)
        urgencies["Climax Top"] = "trim"
        refs["Climax Top"] = ref

    hit, notes, ref = _trailing_giveback(frame)
    if hit:
        labels.append("Trailing Give-Back")
        details.extend(notes)
        urgencies["Trailing Give-Back"] = "tighten"
        refs["Trailing Give-Back"] = ref

    hit, notes, bases = _late_stage(frame)
    if hit:
        labels.append("Late-Stage Base")
        details.extend(notes)
        urgencies["Late-Stage Base"] = "trim"
        refs["Late-Stage Base"] = float(frame["Close"].iloc[-1])

    if not labels:
        return None

    # Optional RS deterioration note (does not create its own label alone).
    if spy_close is not None and len(frame) >= 50:
        left, right = frame["Close"].align(spy_close.astype(float), join="inner")
        if len(left) >= 50:
            line = left / right.replace(0, np.nan)
            change = float(line.iloc[-1] / line.iloc[-22] - 1.0) if len(line) >= 22 else 0.0
            if change <= -0.05 and any(
                name in labels
                for name in ("Climax Top", "50-Day Breakdown", "Trailing Give-Back")
            ):
                details.append(
                    f"Relative-strength line is down {abs(change):.0%} over the last month."
                )

    ordered = [name for name in SELL_ORDER if name in labels]
    primary = ordered[0]
    urgency = urgencies[primary]
    # Escalate urgency if a hard sell is present alongside a trim.
    if any(urgencies[name] == "sell" for name in ordered):
        urgency = "sell"
        for name in ordered:
            if urgencies[name] == "sell":
                primary = name
                break

    status = {
        "sell": "Sell signal. Cut or exit; do not average down.",
        "trim": "Profit-taking / reduce signal. Bank partials into strength or into damage.",
        "tighten": "Tighten the stop. The easy part of the move is aging.",
    }[urgency]

    score = 0.0
    score += 6 if "Stage 3/4 Breakdown" in labels else 0
    score += 5 if "Failed Breakout" in labels else 0
    score += 4 if "50-Day Breakdown" in labels else 0
    score += 4 if "Climax Top" in labels else 0
    score += 3 if "Trailing Give-Back" in labels else 0
    score += 2 if "Late-Stage Base" in labels else 0

    return SellSetup(
        labels=ordered,
        primary=primary,
        urgency=urgency,
        status=status,
        actionable=True,
        quality=score,
        details=details,
        reference_price=refs.get(primary),
    )
