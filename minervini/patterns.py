"""Chart setups from Trade Like a Stock Market Wizard and Think and Trade Like a Champion.

The buyable structures are:

- VCP: two to six pullbacks, each about half the one before it, with volume drying up
- Cup with handle: the saucer-with-platform, handle in the upper third
- 3-C: cup completion cheat, a tight pause in the middle of the cup
- Low cheat: the same pause in the lower third
- Double bottom: a W that undercuts or tests, then pauses on the right side
- Flat base / Darvas box: four to seven tight sideways weeks, about 10 to 15% deep
- Power play / high tight flag: a 100%+ thrust inside eight weeks, then a 3 to 6 week flag

Every one of them is timed off a pivot, the high of the final tight area.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd


SETUP_ORDER = (
    "Power Play",
    "Cup with Handle",
    "Double Bottom",
    "3-C",
    "Low Cheat",
    "Flat Base",
    "VCP",
)


@dataclass
class Setup:
    labels: list[str]
    primary: str
    footprint: str
    weeks: int
    depths: list[float]
    pivot: float
    stop: float
    pct_from_pivot: float
    status: str
    actionable: bool
    volume_note: str
    quality: float
    details: list[str] = field(default_factory=list)
    base_number: int | None = None
    excluded_reason: str = ""

    @property
    def identified(self) -> bool:
        return bool(self.labels) and not self.excluded_reason


def to_weekly(daily: pd.DataFrame) -> pd.DataFrame:
    frame = daily[["Open", "High", "Low", "Close", "Volume"]].astype(float).copy()
    frame.index = pd.to_datetime(frame.index)
    if getattr(frame.index, "tz", None) is not None:
        frame.index = frame.index.tz_localize(None)
    weekly = frame.resample("W-FRI").agg(
        {"Open": "first", "High": "max", "Low": "min", "Close": "last", "Volume": "sum"}
    )
    return weekly.dropna(subset=["Close"])


def zigzag(high: np.ndarray, low: np.ndarray, pct: float = 0.05) -> list[tuple[int, float, str]]:
    """Alternate swing highs and lows. A swing prints after a reversal of `pct`."""
    n = len(high)
    if n == 0:
        return []
    pivots: list[tuple[int, float, str]] = []
    direction = 0
    ext_i = 0
    ext_p = float(high[0])
    floor = float(low[0])
    for i in range(1, n):
        hi = float(high[i])
        lo = float(low[i])
        if direction == 0:
            if hi >= ext_p:
                ext_p = hi
                ext_i = i
            if lo <= floor * (1 - pct) or (ext_p > 0 and lo <= ext_p * (1 - pct) and i > 1):
                pivots.append((ext_i, ext_p, "H"))
                direction = -1
                ext_i = i
                ext_p = lo
            elif hi >= floor * (1 + pct):
                direction = 1
                ext_i = i
                ext_p = hi
        elif direction > 0:
            if hi >= ext_p:
                ext_p = hi
                ext_i = i
            elif lo <= ext_p * (1 - pct):
                pivots.append((ext_i, ext_p, "H"))
                direction = -1
                ext_i = i
                ext_p = lo
        else:
            if lo <= ext_p:
                ext_p = lo
                ext_i = i
            elif hi >= ext_p * (1 + pct):
                pivots.append((ext_i, ext_p, "L"))
                direction = 1
                ext_i = i
                ext_p = hi
    if direction > 0:
        pivots.append((ext_i, ext_p, "H"))
    elif direction < 0:
        pivots.append((ext_i, ext_p, "L"))
    return pivots


def swing_contractions(high: np.ndarray, low: np.ndarray, pct: float = 0.05) -> list[dict]:
    """Pullbacks from a swing high to the next swing low, left to right."""
    points = zigzag(high, low, pct=pct)
    if len(high) == 0:
        return []
    if not points or points[0][2] != "H" or points[0][0] > 1:
        peak_i = int(np.argmax(high[: max(1, len(high) // 3 + 1)]))
        points = [(peak_i, float(high[peak_i]), "H")] + [p for p in points if p[0] > peak_i]
    contractions: list[dict] = []
    for left, right in zip(points, points[1:]):
        if left[2] == "H" and right[2] == "L" and left[1] > 0:
            contractions.append(
                {
                    "high": float(left[1]),
                    "low": float(right[1]),
                    "depth": (float(left[1]) - float(right[1])) / float(left[1]),
                    "high_i": int(left[0]),
                    "low_i": int(right[0]),
                }
            )
    return contractions


def contraction_depths(high: np.ndarray, low: np.ndarray, pct: float = 0.05) -> list[float]:
    return [item["depth"] for item in swing_contractions(high, low, pct=pct)]


def vcp_quality(depths: list[float]) -> str | None:
    """Return 'classic' or 'constructive', or None when the series is not a VCP.

    Classic means each pullback is about half the prior one (no more than 80% of it).
    Constructive means the pullbacks still shrink, and the last one is at most
    two-thirds of the first.
    """
    if not 2 <= len(depths) <= 6:
        return None
    if depths[0] < 0.08 or depths[-1] > 0.15:
        return None
    if depths[-1] > depths[0] * 0.65:
        return None
    # Each pullback has to be meaningfully smaller. About half is classic; 85% of the prior one still counts.
    if any(later > earlier * 0.85 for earlier, later in zip(depths, depths[1:])):
        return None
    if all(later <= earlier * 0.70 + 0.005 for earlier, later in zip(depths, depths[1:])):
        return "classic"
    return "constructive"


def count_bases(weekly: pd.DataFrame) -> tuple[int, str]:
    """Base count since the last time the stock lived under its 40-week average.

    Bases 1 and 2 are the early advance. Bases 3 and 4 can still work.
    Base 5 and later are the crowded, failure-prone stage he uses as a sell zone.
    """
    close = weekly["Close"].astype(float)
    high = weekly["High"].astype(float)
    low = weekly["Low"].astype(float)
    ma40 = close.rolling(40, min_periods=40).mean()
    if len(close) < 45:
        return 1, "not enough weekly history to count bases; treated as early"

    completed = 0
    peak = float(high.iloc[40])
    in_pullback = False
    pullback_weeks = 0
    pullback_depth = 0.0
    below = 0
    forming = False

    for i in range(40, len(close)):
        c = float(close.iloc[i])
        h = float(high.iloc[i])
        lo = float(low.iloc[i])
        m = ma40.iloc[i]
        if pd.notna(m) and c < float(m):
            below += 1
        else:
            below = 0
        if below >= 6:
            completed = 0
            peak = h
            in_pullback = False
            pullback_weeks = 0
            pullback_depth = 0.0
            forming = False
            continue
        if h >= peak:
            if in_pullback and pullback_depth >= 0.10 and pullback_weeks >= 5:
                completed += 1
            in_pullback = False
            pullback_weeks = 0
            pullback_depth = 0.0
            forming = False
            peak = h
        else:
            depth = (peak - lo) / peak if peak else 0.0
            if depth >= 0.08:
                in_pullback = True
            if in_pullback:
                pullback_weeks += 1
                pullback_depth = max(pullback_depth, depth)
                forming = pullback_depth >= 0.08

    if forming:
        number = completed + 1
        phase = "forming"
    else:
        number = max(completed, 1)
        phase = "advancing"
    if number <= 2:
        tone = "early"
    elif number <= 4:
        tone = "later, still tradable with tighter expectations"
    else:
        tone = "late-stage and failure-prone"
    return number, f"base {number} ({phase}, {tone})"


def _prior_advance(weekly: pd.DataFrame, peak_index: int, peak_price: float) -> float:
    start = max(0, peak_index - 150)
    window = weekly.iloc[start:peak_index]
    if window.empty or peak_price <= 0:
        return 0.0
    low = float(window["Low"].min())
    if low <= 0:
        return 0.0
    return peak_price / low - 1.0


def _power_play(weekly: pd.DataFrame, base_number: int) -> dict | None:
    best: dict | None = None
    for flag_weeks in range(2, 7):
        if len(weekly) < flag_weeks + 8:
            continue
        flag = weekly.iloc[-flag_weeks:]
        pole = weekly.iloc[-(flag_weeks + 8) : -flag_weeks]
        pole_low = float(pole["Low"].min())
        pole_high = float(pole["High"].max())
        if pole_low <= 0:
            continue
        if int(pole["Low"].values.argmin()) > int(pole["High"].values.argmax()):
            continue
        gain = pole_high / pole_low - 1.0
        if gain < 1.0:
            continue
        flag_high = float(flag["High"].max())
        flag_low = float(flag["Low"].min())
        if flag_high <= 0:
            continue
        flag_depth = (flag_high - flag_low) / flag_high
        price = float(weekly["Close"].iloc[-1])
        limit = 0.25 if price < 15 else 0.20
        if flag_depth > limit or flag_high < pole_high * 0.90:
            continue
        pre = weekly.iloc[: -(flag_weeks + 8)]
        volume_ok = True
        if len(pre) >= 8 and float(pre["Volume"].iloc[-8:].mean()) > 0:
            volume_ok = float(pole["Volume"].mean()) >= float(pre["Volume"].iloc[-8:].mean()) * 1.3
        # Already a huge winner before this thrust: not the quiet Stage 1 explosion.
        pre_gain = 0.0
        if len(pre) >= 26 and float(pre["Low"].iloc[-26:].min()) > 0:
            pre_gain = float(pre["High"].iloc[-26:].max()) / float(pre["Low"].iloc[-26:].min()) - 1.0
        late = base_number >= 4 or pre_gain >= 1.5
        quality = 6 + gain + (1 if volume_ok else 0) + (0.5 if flag_depth <= 0.10 else 0)
        if late:
            quality -= 5
        candidate = {
            "gain": gain,
            "flag_weeks": flag_weeks,
            "flag_depth": flag_depth,
            "pivot": flag_high,
            "stop": flag_low,
            "volume_ok": volume_ok,
            "needs_vcp": flag_depth > 0.10,
            "late": late,
            "quality": quality,
        }
        if best is None or candidate["quality"] > best["quality"]:
            best = candidate
    return best


def _trailing_pause(daily: pd.DataFrame) -> dict | None:
    """Tightest recent window of 5 to 15 sessions, if it is a real contraction."""
    best = None
    for bars in (5, 8, 10, 12, 15):
        if len(daily) < bars:
            continue
        window = daily.iloc[-bars:]
        hi = float(window["High"].max())
        lo = float(window["Low"].min())
        if hi <= 0:
            continue
        depth = (hi - lo) / hi
        if depth > 0.12:
            continue
        candidate = {"bars": bars, "high": hi, "low": lo, "depth": depth}
        # Prefer a genuine multi-day shelf over a one-week sliver when both are tight.
        if best is None or depth < best["depth"] - 0.005 or (
            abs(depth - best["depth"]) <= 0.005 and bars > best["bars"]
        ):
            best = candidate
    return best


def _volume_note(daily: pd.DataFrame, pause_bars: int) -> tuple[bool, bool, str]:
    volume = daily["Volume"].astype(float)
    if len(volume) < 50:
        return False, False, "not enough volume history"
    avg50 = float(volume.iloc[-50:].mean())
    recent_n = max(5, min(pause_bars, 15))
    recent = float(volume.iloc[-recent_n:].mean())
    quiet_day = float(volume.iloc[-10:].min()) if len(volume) >= 10 else recent
    last = float(volume.iloc[-1])
    # Dry-up is the pivot area as a whole trading below average, not one quiet print.
    dry = avg50 > 0 and recent < avg50
    expanding = avg50 > 0 and last >= avg50 * 1.40
    if avg50 <= 0:
        return False, False, "volume average is unavailable"
    if dry and quiet_day < avg50 * 0.55:
        text = (
            f"pivot-area volume is {recent / avg50:.2f}x the 50-day average, "
            f"with a session down to {quiet_day / avg50:.2f}x"
        )
    elif dry:
        text = f"pivot-area volume is {recent / avg50:.2f}x the 50-day average"
    else:
        text = f"volume is still {recent / avg50:.2f}x the 50-day average; supply has not dried up"
    if expanding and not dry:
        text += f"; the latest bar is {last / avg50:.2f}x, which is not a dry-up breakout"
    elif expanding and dry:
        text += f"; the latest bar expanded to {last / avg50:.2f}x"
    return dry, expanding, text


def _status(price: float, pivot: float, dry: bool, expanding: bool) -> tuple[str, bool, float]:
    if pivot <= 0:
        return "No pivot", False, 0.0
    pct = price / pivot - 1.0
    if pct > 0.05:
        return (
            f"Extended {pct:.1%} past the pivot. He buys close to the pivot, not after a chase.",
            False,
            pct,
        )
    if pct > 0:
        if expanding:
            return (
                f"Buy zone. Price is {pct:.1%} through the pivot and volume is expanding.",
                True,
                pct,
            )
        return (
            f"Through the pivot by {pct:.1%}, but breakout volume is not there yet.",
            True,
            pct,
        )
    if pct >= -0.08 and dry:
        return (
            f"Set up {abs(pct):.1%} under the pivot. Supply is drying up; the buy is a break of the pivot.",
            True,
            pct,
        )
    if pct >= -0.12:
        return (
            f"Inside the base, {abs(pct):.1%} under the pivot. The pattern is here; the entry is not.",
            False,
            pct,
        )
    return (
        f"Still {abs(pct):.1%} under the pivot. Too early to call this the buy point.",
        False,
        pct,
    )


def _footprint(weeks: int, depths: list[float]) -> str:
    if not depths:
        return f"{weeks}W"
    first = int(round(depths[0] * 100))
    last = int(round(depths[-1] * 100))
    return f"{weeks}W {first}/{last} {len(depths)}T"


def _consider_segment(
    weekly: pd.DataFrame,
    daily: pd.DataFrame,
    weeks: int,
    base_number: int,
    power: dict | None,
) -> Setup | None:
    if len(weekly) < weeks + 8:
        return None
    seg = weekly.iloc[-weeks:]
    high = seg["High"].to_numpy(dtype=float)
    low = seg["Low"].to_numpy(dtype=float)
    peak_i = int(np.argmax(high))
    peak = float(high[peak_i])
    if peak <= 0 or peak_i > weeks - 2:
        return None
    # A base is a pause near the highs. A bounce inside a breakdown is not a setup.
    if len(daily) >= 200:
        sma200 = float(daily["Close"].rolling(200).mean().iloc[-1])
        if float(daily["Close"].iloc[-1]) < sma200:
            return None
    trail = daily["High"].iloc[-252:] if len(daily) >= 252 else daily["High"]
    cycle_high = float(trail.max()) if len(trail) else peak
    if cycle_high > 0 and peak < cycle_high * 0.90:
        return None
    trough_i = peak_i + int(np.argmin(low[peak_i:]))
    trough = float(low[trough_i])
    depth = (peak - trough) / peak
    price = float(seg["Close"].iloc[-1])
    if depth > 0.60:
        return None

    pause = _trailing_pause(daily)
    swings = swing_contractions(high[peak_i:], low[peak_i:], pct=0.05)
    depths = [item["depth"] for item in swings]
    pivot = peak
    stop = trough
    pause_bars = 5
    if swings:
        # The buy pivot is the high of the last contraction, and the stop is that contraction's low.
        pivot = swings[-1]["high"]
        stop = swings[-1]["low"]
    if pause is not None and (not depths or pause["depth"] < depths[-1] * 0.85):
        pause_bars = int(pause["bars"])
        depths.append(float(pause["depth"]))
        pivot = float(pause["high"])
        stop = float(pause["low"])
    elif pause is not None:
        pause_bars = int(pause["bars"])

    # The final low has to be current. An old base buried inside a new trend is not today's setup.
    if trough_i < weeks - 10 and (pause is None or price > pivot * 1.08):
        return None
    if price > pivot * 1.12:
        return None

    advance = _prior_advance(weekly, len(weekly) - weeks + peak_i, peak)
    base_range = peak - trough
    if pause is not None and base_range > 0:
        pause_pos = ((pause["high"] + pause["low"]) / 2 - trough) / base_range
        pause_low_pos = (pause["low"] - trough) / base_range
    else:
        pause_pos = 1.0
        pause_low_pos = 1.0

    quality_vcp = vcp_quality(depths)
    labels: list[str] = []
    details: list[str] = []
    turned_up = pause is not None and price >= pause["low"] + 0.40 * (pause["high"] - pause["low"])

    cupish = (
        7 <= weeks <= 45
        and 0.15 <= depth <= 0.50
        and peak_i <= max(2, int(weeks * 0.40))
        and trough_i <= int(weeks * 0.80)
        and advance >= 0.25
    )
    short_cup = (
        5 <= weeks <= 45
        and 0.15 <= depth <= 0.50
        and peak_i <= max(2, int(weeks * 0.45))
        and advance >= 0.25
    )
    handle = (
        cupish
        and pause is not None
        and pause["depth"] <= 0.15
        and pause_low_pos >= 0.67
        and pause["depth"] < depth * 0.75
    )
    three_c = (
        short_cup
        and pause is not None
        and turned_up
        and 0.03 <= pause["depth"] <= 0.10
        and 0.33 <= pause_pos <= 0.72
        and pause_low_pos < 0.67
    )
    low_cheat = (
        pause is not None
        and turned_up
        and 0.03 <= pause["depth"] <= 0.10
        and pause_pos < 0.38
        and 0.15 <= depth <= 0.50
        and weeks >= 3
        and (advance >= 0.25 or len(weekly) < 80)
    )

    swing_lows = [p for p in zigzag(high, low, pct=0.08) if p[2] == "L"]
    double = False
    # A double bottom is a clean W: two lows, and only two, then a rally off the second.
    if len(swing_lows) == 2 and base_range > 0:
        a, b = swing_lows
        if b[0] - a[0] >= 3 and a[1] > 0 and b[0] <= weeks - 2:
            undercut = (b[1] - a[1]) / a[1]
            between = high[a[0] : b[0] + 1]
            mid = float(between.max()) if len(between) else 0.0
            rally = mid / max(a[1], b[1]) - 1.0 if max(a[1], b[1]) else 0.0
            tested = -0.08 <= undercut <= 0.03
            both_are_the_low = max(a[1], b[1]) <= trough * 1.05
            recovered = price >= b[1] * 1.08 and price >= trough + 0.45 * base_range
            mid_below_high = mid < peak * 0.98
            double = (
                tested
                and rally >= 0.08
                and both_are_the_low
                and recovered
                and mid_below_high
                and pause is not None
                and weeks >= 7
                and 0.15 <= depth <= 0.50
                and peak_i <= max(2, int(weeks * 0.45))
            )

    flat = (
        4 <= weeks <= 8
        and 0.08 <= depth <= 0.15
        and price >= trough + 0.60 * base_range
        and (power is None)
    )

    if power is not None and weeks <= power["flag_weeks"] + 1:
        # The power-play flag is judged on its own window, not on a long cup segment.
        pass

    if handle:
        labels.append("Cup with Handle")
        details.append(
            f"Cup is {depth:.0%} deep over {weeks} weeks after a {advance:.0%} advance. "
            "The handle is in the upper third."
        )
    elif double and (handle or pause is not None):
        labels.append("Double Bottom")
        details.append(
            "Two lows test or undercut each other, with a pivot on the right side rather than a straight run off the low."
        )
    elif three_c:
        labels.append("3-C")
        details.append(
            f"Cup completion cheat: a {pause['depth']:.0%} pause in the middle of a {depth:.0%} cup."
        )
    elif low_cheat and not handle:
        labels.append("Low Cheat")
        details.append(
            f"Low cheat in the bottom third, {pause['depth']:.0%} tight. This is the earliest and riskiest of the cheat areas."
        )

    if flat and "Cup with Handle" not in labels and "3-C" not in labels:
        labels.append("Flat Base")
        details.append(
            f"Flat base / Darvas box, {weeks} weeks and {depth:.0%} deep, with no shrinking-T sequence required."
        )

    if quality_vcp and "Flat Base" not in labels and weeks >= 6:
        labels.append("VCP")
        path = " → ".join(f"{d:.0%}" for d in depths)
        details.append(
            f"{quality_vcp.capitalize()} VCP, {len(depths)} contractions ({path}). "
            "Each pullback is smaller than the one before it."
        )

    if not labels:
        return None

    dry, expanding, volume_text = _volume_note(daily, pause_bars)
    volume_blocks_vcp = False
    if "VCP" in labels and not dry:
        if labels == ["VCP"]:
            volume_blocks_vcp = True
            details.append(
                "The contractions are in place, but volume has not dried up, so this is not a finished VCP entry."
            )
        else:
            labels.remove("VCP")
            details.append(
                "Price contracted, but volume did not dry up, so the VCP overlay is not counted."
            )
    if not labels:
        return None

    if depth > 0.50:
        details.append("Correction is deeper than 50%. He treats corrections past 60% as usually too deep; this one is borderline.")

    status, actionable, pct = _status(price, pivot, dry, expanding)
    risk = (pivot - stop) / pivot if pivot else 0.0
    if risk > 0.08:
        details.append(
            f"Stop {stop:.2f} is {risk:.1%} under the pivot, wider than the 7–8% maximum loss he sizes for at the entry."
        )
    elif risk > 0:
        details.append(f"Stop {stop:.2f} is {risk:.1%} under the pivot.")

    # Primary name follows the structural setup; VCP is the overlay when both exist.
    structural = [name for name in SETUP_ORDER if name in labels and name != "VCP"]
    if structural and "VCP" in labels:
        primary = f"{structural[0]} with VCP"
    elif structural:
        primary = structural[0]
    else:
        primary = "VCP"

    score = 0.0
    score += 5 if "VCP" in labels else 0
    score += 4 if "Cup with Handle" in labels else 0
    score += 4 if "Double Bottom" in labels else 0
    score += 4 if "3-C" in labels else 0
    score += 3 if "Low Cheat" in labels else 0
    score += 2 if "Flat Base" in labels else 0
    score += 2 if dry else 0
    score += 2 if abs(pct) <= 0.03 else 0
    score -= 2 if depth > 0.45 else 0
    score -= max(0.0, pct) * 20

    return Setup(
        labels=labels,
        primary=primary,
        footprint=_footprint(weeks, depths if depths else [depth]),
        weeks=weeks,
        depths=depths if depths else [depth],
        pivot=pivot,
        stop=stop,
        pct_from_pivot=pct,
        status=status,
        actionable=actionable and not volume_blocks_vcp,
        volume_note=volume_text,
        quality=score,
        details=details,
        base_number=base_number,
        excluded_reason=(
            "VCP price structure only. Volume in the pivot area is still above the 50-day average, so it is not a finished entry."
            if volume_blocks_vcp
            else ""
        ),
    )


def _power_setup(weekly: pd.DataFrame, daily: pd.DataFrame, power: dict, base_number: int) -> Setup:
    price = float(daily["Close"].iloc[-1])
    dry, expanding, volume_text = _volume_note(daily, power["flag_weeks"] * 5)
    status, actionable, pct = _status(price, power["pivot"], dry, expanding)
    labels = ["Power Play"]
    details = [
        (
            f"Thrust of {power['gain']:.0%} within eight weeks, then a {power['flag_weeks']}-week flag "
            f"that corrected {power['flag_depth']:.0%}."
        )
    ]
    if power["flag_depth"] <= 0.10:
        details.append("The flag is already inside 10%, so an extra volatility contraction is not required.")
    elif dry:
        labels.append("VCP")
        details.append("Flag is wider than 10% and volume has dried up, so the VCP overlay is present.")
    else:
        details.append("Flag is wider than 10%. Treat it as a power play only if the right side keeps tightening.")
    if not power["volume_ok"]:
        details.append("The thrust did not show an obvious volume surge versus the prior two months.")
    if price < 15 and power["flag_depth"] > 0.20:
        details.append("Lower-priced names are allowed up to about a 25% flag.")
    excluded = ""
    if power["late"]:
        excluded = (
            "Power-play shape is there, but the stock was already a late-stage or extended winner before the thrust. He usually skips those."
        )
        actionable = False
    primary = "Power Play with VCP" if "VCP" in labels else "Power Play"
    return Setup(
        labels=labels,
        primary=primary,
        footprint=f"{power['flag_weeks']}W flag after {power['gain']:.0%} thrust",
        weeks=power["flag_weeks"],
        depths=[power["flag_depth"]],
        pivot=power["pivot"],
        stop=power["stop"],
        pct_from_pivot=pct,
        status=status,
        actionable=actionable and not excluded,
        volume_note=volume_text,
        quality=power["quality"] + (2 if dry else 0),
        details=details,
        base_number=base_number,
        excluded_reason=excluded,
    )


def detect_setup(daily: pd.DataFrame) -> Setup | None:
    """Return the current setup, or None when no Minervini entry structure is present."""
    if daily is None or len(daily) < 40:
        return None
    weekly = to_weekly(daily)
    if len(weekly) < 12:
        return None
    base_number, base_text = count_bases(weekly)
    power = _power_play(weekly, base_number)
    best: Setup | None = None
    longest = min(65, len(weekly) - 8)
    for weeks in range(3, max(4, longest) + 1):
        found = _consider_segment(weekly, daily, weeks, base_number, power)
        if found is None:
            continue
        if best is None or found.quality > best.quality + 0.25:
            best = found
        elif best is not None and abs(found.quality - best.quality) <= 0.25 and found.weeks < best.weeks:
            best = found

    power_setup = None
    if power is not None:
        below_200 = False
        if len(daily) >= 200:
            sma200 = float(daily["Close"].rolling(200).mean().iloc[-1])
            below_200 = float(daily["Close"].iloc[-1]) < sma200
        if not below_200:
            power_setup = _power_setup(weekly, daily, power, base_number)
    if power_setup is not None and (best is None or power_setup.quality >= best.quality):
        chosen = power_setup
    else:
        chosen = best
    if chosen is None:
        return None

    chosen.details.insert(0, f"Base count: {base_text}.")
    if base_number >= 5 and "Power Play" not in chosen.labels:
        chosen.excluded_reason = (
            f"Pattern matches, but this is {base_text}. Bases 5 and 6 are where he looks to sell, not buy."
        )
        chosen.actionable = False
    elif base_number >= 4 and "Power Play" not in chosen.labels:
        chosen.details.append(
            "This is a later base. Bases 3 and 4 can work, but they are trading opportunities, not the easy early advance."
        )
    return chosen
