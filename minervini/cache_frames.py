"""Read Angel daily candle frames from the local cache without logging in."""

from __future__ import annotations

from pathlib import Path

import pandas as pd

CACHE_DIR = Path(__file__).resolve().parents[1] / ".cache" / "angel"


def read_cached_frame(symbol: str) -> pd.DataFrame | None:
    path = CACHE_DIR / f"{symbol.upper()}.json"
    if not path.exists():
        return None
    frame = pd.read_json(path)
    if frame.empty:
        return None
    frame.index = pd.to_datetime(frame.index)
    frame = frame.sort_index()
    cols = [c for c in ("Open", "High", "Low", "Close", "Volume") if c in frame.columns]
    if len(cols) < 5:
        return None
    return frame[cols]


def load_cached_frames(symbols: list[str]) -> tuple[dict[str, pd.DataFrame], pd.Series | None]:
    frames: dict[str, pd.DataFrame] = {}
    for symbol in symbols:
        bare = symbol.upper().removesuffix(".NS").removesuffix(".BO")
        if bare == "NIFTY":
            continue
        frame = read_cached_frame(bare)
        if frame is not None and len(frame) >= 40:
            frames[bare] = frame
    nifty = read_cached_frame("NIFTY50")
    spy_close = None if nifty is None else nifty["Close"]
    return frames, spy_close
