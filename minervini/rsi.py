"""Daily and weekly RSI oversold detection (Wilder RSI, period 14)."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from minervini.patterns import to_weekly


@dataclass
class RsiSetup:
    rsi_daily: float
    rsi_weekly: float
    daily_oversold: bool
    weekly_oversold: bool
    status: str

    @property
    def both_oversold(self) -> bool:
        return self.daily_oversold and self.weekly_oversold


def wilder_rsi(close: pd.Series, period: int = 14) -> pd.Series:
    """Wilder's RSI. Returns a series aligned to `close`."""
    values = pd.to_numeric(close, errors="coerce").astype(float)
    delta = values.diff()
    gain = delta.clip(lower=0.0)
    loss = (-delta).clip(lower=0.0)
    avg_gain = gain.ewm(alpha=1 / period, adjust=False, min_periods=period).mean()
    avg_loss = loss.ewm(alpha=1 / period, adjust=False, min_periods=period).mean()
    rs = avg_gain / avg_loss.replace(0.0, np.nan)
    rsi = 100.0 - (100.0 / (1.0 + rs))
    rsi = rsi.where(avg_loss != 0.0, 100.0)
    rsi = rsi.where(avg_gain != 0.0, 0.0)
    return rsi


def detect_rsi(
    daily: pd.DataFrame,
    *,
    period: int = 14,
    threshold: float = 30.0,
) -> RsiSetup | None:
    """Return the latest RSI reading when enough history exists."""
    if daily is None or len(daily) < period + 5:
        return None
    daily_rsi = wilder_rsi(daily["Close"], period=period)
    if daily_rsi.dropna().empty:
        return None
    rsi_d = float(daily_rsi.iloc[-1])
    if not np.isfinite(rsi_d):
        return None

    weekly = to_weekly(daily)
    if len(weekly) < period + 2:
        return None
    weekly_rsi = wilder_rsi(weekly["Close"], period=period)
    if weekly_rsi.dropna().empty:
        return None
    rsi_w = float(weekly_rsi.iloc[-1])
    if not np.isfinite(rsi_w):
        return None

    daily_os = rsi_d < threshold
    weekly_os = rsi_w < threshold
    if daily_os and weekly_os:
        status = (
            f"Both timeframes oversold: daily RSI {rsi_d:.1f} and weekly RSI {rsi_w:.1f} "
            f"are under {threshold:.0f}."
        )
    elif daily_os:
        status = f"Daily RSI {rsi_d:.1f} is under {threshold:.0f}; weekly RSI {rsi_w:.1f} is not."
    elif weekly_os:
        status = f"Weekly RSI {rsi_w:.1f} is under {threshold:.0f}; daily RSI {rsi_d:.1f} is not."
    else:
        status = f"Neither timeframe is oversold (daily {rsi_d:.1f}, weekly {rsi_w:.1f})."

    return RsiSetup(
        rsi_daily=rsi_d,
        rsi_weekly=rsi_w,
        daily_oversold=daily_os,
        weekly_oversold=weekly_os,
        status=status,
    )
