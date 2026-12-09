"""Daily NSE candles from the Angel One account already set up in OI with stocks.

Candles come from SmartAPI getCandleData, the same call that project uses.
The login values stay in that project's .env and are never copied here.
"""

from __future__ import annotations

import json
import logging
import os
import time
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

log = logging.getLogger(__name__)

IST = ZoneInfo("Asia/Kolkata")


def _now_ist() -> datetime:
    """Naive IST wall-clock time. CI runners are on UTC; NSE sessions and Angel's
    fromdate/todate are IST."""
    return datetime.now(IST).replace(tzinfo=None)

PROJECT_ROOT = Path(__file__).resolve().parents[1]
OI_ROOT = Path("/Users/abhilashmunnur/OI with stocks")
# Prefer the local OI .env when present; CI / GitHub Actions use process env / Secrets.
ENV_CANDIDATES = (
    OI_ROOT / ".env",
    PROJECT_ROOT / ".env",
)
SCRIP_URL = "https://margincalculator.angelone.in/OpenAPI_File/files/OpenAPIScripMaster.json"
NIFTY_TOKEN = "99926000"
# Angel allows about 2,000 calendar days of daily candles in one request.
MAX_CALENDAR_DAYS = 1990
CANDLE_INTERVAL_SECONDS = 1.1
RATE_LIMIT_BACKOFF_SECONDS = (6, 15, 30)
AUTH_ERROR_CODES = {"AG8001", "AG8002", "AG8003", "AB1010", "AB1011", "AB8050", "AB8051"}
CACHE_DIR = PROJECT_ROOT / ".cache" / "angel"
SCRIP_CACHE = CACHE_DIR / "angelone_scrip_master.json"


class AngelCandleError(RuntimeError):
    pass


def _bars_to_frame(rows: list) -> pd.DataFrame:
    records = []
    for row in rows:
        if not row or len(row) < 5:
            continue
        stamp = str(row[0]).replace("T", " ")[:19]
        volume = float(row[5]) if len(row) > 5 and row[5] not in (None, "") else 0.0
        records.append(
            {
                "Date": pd.Timestamp(stamp),
                "Open": float(row[1]),
                "High": float(row[2]),
                "Low": float(row[3]),
                "Close": float(row[4]),
                "Volume": volume,
            }
        )
    if not records:
        return pd.DataFrame(columns=["Open", "High", "Low", "Close", "Volume"])
    frame = pd.DataFrame.from_records(records).set_index("Date").sort_index()
    frame = frame[~frame.index.duplicated(keep="last")]
    return frame


class AngelCandles:
    def __init__(self) -> None:
        import logzero
        import pyotp
        from dotenv import load_dotenv
        from SmartApi import SmartConnect

        logzero.loglevel(logging.CRITICAL)
        for env_path in ENV_CANDIDATES:
            if env_path.exists():
                load_dotenv(env_path)
                break
        else:
            load_dotenv()
        api_key = os.getenv("ANGEL_API_KEY", "").strip()
        client_code = os.getenv("ANGEL_CLIENT_CODE", "").strip()
        pin = os.getenv("ANGEL_PIN", "").strip()
        totp_secret = os.getenv("ANGEL_TOTP_SECRET", "").strip()
        if not all([api_key, client_code, pin, totp_secret]):
            raise AngelCandleError(
                "Angel One login values are missing. Set ANGEL_API_KEY, "
                "ANGEL_CLIENT_CODE, ANGEL_PIN, and ANGEL_TOTP_SECRET in the "
                "environment (GitHub Secrets) or in a local .env."
            )
        self._client_code = client_code
        self._pin = pin
        self._totp_secret = totp_secret
        self.client = SmartConnect(api_key=api_key)
        self.client.timeout = 30
        self._pyotp = pyotp
        self._last_candle_call = 0.0
        self.login()
        self.tokens = self._equity_tokens()

    def login(self) -> None:
        session = self.client.generateSession(
            self._client_code, self._pin, self._pyotp.TOTP(self._totp_secret).now()
        )
        if not session or not session.get("status"):
            message = (session or {}).get("message", "unknown error")
            raise AngelCandleError(f"Angel One login failed: {message}")

    def close(self) -> None:
        try:
            self.client.terminateSession(self._client_code)
        except Exception:
            pass

    def _equity_tokens(self) -> dict[str, str]:
        path = SCRIP_CACHE
        if not path.exists() or (time.time() - path.stat().st_mtime) > 86_400:
            import requests

            path.parent.mkdir(parents=True, exist_ok=True)
            response = requests.get(SCRIP_URL, timeout=120)
            response.raise_for_status()
            path.write_bytes(response.content)
        rows = json.loads(path.read_text(encoding="utf-8"))
        return {
            str(row["symbol"])[:-3].upper(): str(row["token"])
            for row in rows
            if row.get("exch_seg") == "NSE" and str(row.get("symbol", "")).endswith("-EQ")
        }

    def _throttle(self) -> None:
        elapsed = time.monotonic() - self._last_candle_call
        if elapsed < CANDLE_INTERVAL_SECONDS:
            time.sleep(CANDLE_INTERVAL_SECONDS - elapsed)
        self._last_candle_call = time.monotonic()

    def _candle_request(self, exchange: str, token: str, start: datetime, end: datetime) -> list:
        payload = {
            "exchange": exchange,
            "symboltoken": token,
            "interval": "ONE_DAY",
            "fromdate": start.strftime("%Y-%m-%d %H:%M"),
            "todate": end.strftime("%Y-%m-%d %H:%M"),
        }
        rate_hits = 0
        last_message = "no candle response"
        for attempt in range(4):
            self._throttle()
            try:
                response = self.client.getCandleData(payload)
            except Exception as exc:
                text = str(exc).lower()
                if "access rate" in text or "too many" in text or "ab1021" in text:
                    delay = RATE_LIMIT_BACKOFF_SECONDS[
                        min(rate_hits, len(RATE_LIMIT_BACKOFF_SECONDS) - 1)
                    ]
                    rate_hits += 1
                    print(f"  Angel rate limit; sleeping {delay}s", flush=True)
                    time.sleep(delay)
                    continue
                if attempt >= 2:
                    raise AngelCandleError(str(exc)) from exc
                time.sleep(2)
                continue
            if isinstance(response, dict) and response.get("status"):
                return response.get("data") or []
            message = str((response or {}).get("message", "no candle response"))
            code = str((response or {}).get("errorcode", ""))
            last_message = message or code or last_message
            if code in AUTH_ERROR_CODES:
                print("  Angel session expired; logging in again", flush=True)
                self.login()
                continue
            if "rate" in message.lower() or code == "AB1021":
                delay = RATE_LIMIT_BACKOFF_SECONDS[
                    min(rate_hits, len(RATE_LIMIT_BACKOFF_SECONDS) - 1)
                ]
                rate_hits += 1
                print(f"  Angel rate limit; sleeping {delay}s", flush=True)
                time.sleep(delay)
                continue
            raise AngelCandleError(last_message)
        raise AngelCandleError(last_message)

    def _history(self, token: str, exchange: str = "NSE") -> pd.DataFrame:
        end = _now_ist()
        start = end - timedelta(days=MAX_CALENDAR_DAYS)
        try:
            rows = self._candle_request(exchange, token, start, end)
        except AngelCandleError:
            # Some tokens reject the full window. Take it in two halves.
            mid = start + timedelta(days=MAX_CALENDAR_DAYS // 2)
            rows = self._candle_request(exchange, token, start, mid)
            rows += self._candle_request(exchange, token, mid, end)
        return _bars_to_frame(rows)

    def _cache_path(self, key: str) -> Path:
        safe = key.replace(" ", "_").replace("/", "-")
        return CACHE_DIR / f"{safe}.json"

    def _read_cache(self, key: str) -> pd.DataFrame | None:
        path = self._cache_path(key)
        if not path.exists():
            return None
        frame = pd.read_json(path)
        if frame.empty:
            return None
        frame.index = pd.to_datetime(frame.index)
        frame = frame.sort_index()
        return frame[["Open", "High", "Low", "Close", "Volume"]]

    @staticmethod
    def _latest_session(now: datetime | None = None):
        now = now or _now_ist()
        day = now.date()
        if day.weekday() < 5 and (now.hour, now.minute) < (15, 35):
            day -= timedelta(days=1)
        while day.weekday() >= 5:
            day -= timedelta(days=1)
        return day

    def _is_fresh(self, frame: pd.DataFrame) -> bool:
        last = frame.index[-1].to_pydatetime().replace(tzinfo=None).date()
        return last >= self._latest_session()

    def _merge(self, cached: pd.DataFrame, token: str, exchange: str = "NSE") -> pd.DataFrame:
        start = cached.index[-1].to_pydatetime().replace(tzinfo=None) - timedelta(days=5)
        rows = self._candle_request(exchange, token, start, _now_ist())
        fresh = _bars_to_frame(rows)
        if fresh.empty:
            return cached
        frame = pd.concat([cached, fresh])
        frame = frame[~frame.index.duplicated(keep="last")].sort_index()
        return frame

    def _write_cache(self, key: str, frame: pd.DataFrame) -> None:
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        frame.to_json(self._cache_path(key))

    def symbol_history(self, symbol: str) -> pd.DataFrame | None:
        symbol = symbol.upper().removesuffix(".NS").removesuffix(".BO")
        cached = self._read_cache(symbol)
        if cached is not None and self._is_fresh(cached):
            return cached
        token = self.tokens.get(symbol)
        if not token:
            return None
        if cached is not None:
            frame = self._merge(cached, token)
        else:
            frame = self._history(token)
        if frame.empty:
            return None
        self._write_cache(symbol, frame)
        return frame

    def nifty_history(self) -> pd.DataFrame:
        cached = self._read_cache("NIFTY50")
        if cached is not None and self._is_fresh(cached):
            return cached
        if cached is not None:
            frame = self._merge(cached, NIFTY_TOKEN)
        else:
            frame = self._history(NIFTY_TOKEN)
        if frame.empty:
            raise AngelCandleError("Nifty 50 daily candles came back empty.")
        self._write_cache("NIFTY50", frame)
        return frame
