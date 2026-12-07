import pandas as pd

from minervini.rsi import detect_rsi, wilder_rsi


def test_wilder_rsi_bounds():
    close = pd.Series([100 + i * 0.5 for i in range(40)])
    rsi = wilder_rsi(close)
    last = float(rsi.dropna().iloc[-1])
    assert 0 <= last <= 100


def test_detect_rsi_both_oversold_on_falling_series():
    # Steady decline creates low RSI on daily and weekly.
    dates = pd.bdate_range("2023-01-01", periods=260)
    close = pd.Series([200 - i * 0.35 for i in range(260)], index=dates)
    frame = pd.DataFrame(
        {
            "Open": close,
            "High": close * 1.01,
            "Low": close * 0.99,
            "Close": close,
            "Volume": 1_000_000,
        }
    )
    setup = detect_rsi(frame, threshold=30.0)
    assert setup is not None
    assert setup.rsi_daily < 30
    assert setup.rsi_weekly < 30
    assert setup.both_oversold
