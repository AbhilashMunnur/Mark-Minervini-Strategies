"""Synthetic charts for the Trend Template and the entry setups."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from minervini.patterns import count_bases, detect_setup, to_weekly, vcp_quality
from minervini.sells import detect_sell
from minervini.trend import evaluate_trend


def _daily_from_path(closes: list[float], volume: list[float] | None = None) -> pd.DataFrame:
    index = pd.bdate_range("2018-01-02", periods=len(closes))
    close = np.asarray(closes, dtype=float)
    # Keep a little intrabar range so highs and lows are real, without inventing new swings.
    high = close * 1.01
    low = close * 0.99
    open_ = close.copy()
    if volume is None:
        volume = [1_000_000.0] * len(closes)
    return pd.DataFrame(
        {"Open": open_, "High": high, "Low": low, "Close": close, "Volume": volume},
        index=index,
    )


def _stage2_prefix(start: float, end: float, days: int = 280) -> list[float]:
    return list(np.linspace(start, end, days))


class TrendTemplateTests(unittest.TestCase):
    def test_linear_uptrend_passes_with_market_outperformance(self):
        stock = _daily_from_path(_stage2_prefix(20, 80, 320))
        spy = _daily_from_path(_stage2_prefix(100, 130, 320))
        trend = evaluate_trend(stock, spy["Close"], rs_rank=None, universe_size=5)
        self.assertTrue(trend.passed, [c.detail for c in trend.checks if not c.passed])

    def test_downtrend_fails(self):
        stock = _daily_from_path(_stage2_prefix(80, 20, 320))
        spy = _daily_from_path(_stage2_prefix(100, 130, 320))
        trend = evaluate_trend(stock, spy["Close"], rs_rank=95, universe_size=40)
        self.assertFalse(trend.passed)


class VcpRuleTests(unittest.TestCase):
    def test_classic_contraction(self):
        self.assertEqual(vcp_quality([0.25, 0.12, 0.05]), "classic")

    def test_expanding_pullback_is_rejected(self):
        self.assertIsNone(vcp_quality([0.10, 0.18, 0.06]))

    def test_single_pullback_is_not_a_vcp(self):
        self.assertIsNone(vcp_quality([0.20]))


class PatternTests(unittest.TestCase):
    def test_cup_with_handle_and_vcp(self):
        # Long Stage 2 rise, a 25% cup, a rally, then a tight handle in the upper third.
        prices = _stage2_prefix(30, 100, 220)
        prices += list(np.linspace(100, 75, 25))
        prices += list(np.linspace(75, 97, 20))
        prices += list(np.linspace(97, 94, 8))
        prices += [94.5, 95, 95.2, 95.4]
        volume = [2_000_000.0] * len(prices)
        volume[-12:] = [400_000.0] * 12
        found = detect_setup(_daily_from_path(prices, volume))
        self.assertIsNotNone(found, "expected a cup or VCP")
        labels = set(found.labels)
        self.assertTrue(
            "Cup with Handle" in labels or "VCP" in labels or "3-C" in labels,
            found.labels,
        )
        self.assertLess(found.pivot, 100)
        self.assertGreater(found.pivot, 90)

    def test_power_play(self):
        quiet = [20.0] * 160
        # Eight-week thrust, about 40 sessions, from 20 to 42.
        thrust = list(np.linspace(20, 42, 40))
        flag = [41.5, 40.8, 41.2, 40.6, 41.0, 40.9, 41.3, 41.1, 41.4, 41.2, 41.0]
        volume = [800_000.0] * 160 + [3_000_000.0] * 40 + [500_000.0] * len(flag)
        found = detect_setup(_daily_from_path(quiet + thrust + flag, volume))
        self.assertIsNotNone(found)
        self.assertIn("Power Play", found.labels)
        self.assertFalse(found.excluded_reason)

    def test_deep_collapse_is_not_a_cup(self):
        prices = _stage2_prefix(40, 100, 200)
        prices += list(np.linspace(100, 30, 40))  # 70% collapse
        prices += list(np.linspace(30, 55, 15))
        found = detect_setup(_daily_from_path(prices))
        if found is not None:
            self.assertNotIn("Cup with Handle", found.labels)

    def test_base_count_resets_and_increments(self):
        # Build weekly bars directly through the public weekly converter.
        # Two 12% pullbacks of 6 weeks each, separated by new highs, after a long rise.
        closes = list(np.linspace(10, 40, 80))
        # pullback 1
        closes += list(np.linspace(40, 34, 6))
        closes += list(np.linspace(34, 48, 8))
        # pullback 2, still in progress
        closes += list(np.linspace(48, 42, 6))
        daily = _daily_from_path(closes)
        weekly = to_weekly(daily)
        number, text = count_bases(weekly)
        self.assertGreaterEqual(number, 1)
        self.assertIn("base", text)


class SellSetupTests(unittest.TestCase):
    def test_stage34_breakdown(self):
        # Build Stage 2, stay elevated, then break hard in the last two weeks.
        prices = _stage2_prefix(30, 90, 300)
        prices += [90.0] * 10
        prices += list(np.linspace(90, 62, 12))
        found = detect_sell(_daily_from_path(prices))
        self.assertIsNotNone(found)
        self.assertIn("Stage 3/4 Breakdown", found.labels)
        self.assertEqual(found.urgency, "sell")

    def test_climax_top_after_parabolic_run(self):
        prices = _stage2_prefix(20, 40, 260)
        prices += list(np.linspace(40, 70, 12))  # fast extension
        # Exhaustion: wide range, huge volume, close near the low.
        prices += [72.0]
        volume = [1_000_000.0] * (len(prices) - 1) + [4_500_000.0]
        daily = _daily_from_path(prices, volume)
        # Force a wide high/low on the last bar.
        daily.loc[daily.index[-1], "High"] = 76.0
        daily.loc[daily.index[-1], "Low"] = 68.0
        daily.loc[daily.index[-1], "Open"] = 74.0
        daily.loc[daily.index[-1], "Close"] = 69.0
        found = detect_sell(daily)
        self.assertIsNotNone(found, "expected a climax top")
        self.assertIn("Climax Top", found.labels)

    def test_fifty_day_breakdown_after_extension(self):
        prices = _stage2_prefix(30, 60, 260)
        # Ride above the 50-day, then break it hard.
        prices += list(np.linspace(60, 68, 20))
        prices += [66.0, 64.0, 61.0, 58.0]
        volume = [1_000_000.0] * (len(prices) - 1) + [2_200_000.0]
        found = detect_sell(_daily_from_path(prices, volume))
        self.assertIsNotNone(found)
        self.assertTrue(
            "50-Day Breakdown" in found.labels or "Stage 3/4 Breakdown" in found.labels,
            found.labels if found else None,
        )

    def test_quiet_uptrend_is_not_a_sell(self):
        prices = _stage2_prefix(20, 55, 320)
        found = detect_sell(_daily_from_path(prices))
        self.assertTrue(found is None or "Stage 3/4 Breakdown" not in found.labels)


if __name__ == "__main__":
    unittest.main()
