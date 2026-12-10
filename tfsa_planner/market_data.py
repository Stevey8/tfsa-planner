"""Price data: bundled static CSV snapshots first, live Yahoo Finance as a fallback.

Static snapshots live in data/prices/<TICKER>.csv with metadata in
data/prices/manifest.json. They hold only the first trading day of each month and the
last trading day of each year (adjusted close), which is all the Baseline models read. They stop at the end of the last complete
month; regenerate them with `python scripts/update_prices.py`.
"""

from __future__ import annotations

import importlib
import json
from dataclasses import dataclass
from functools import lru_cache

import pandas as pd

from . import DATA_DIR

CANADIAN_SUFFIXES = (".TO", ".V", ".NE", ".CN")

PRICES_DIR = DATA_DIR / "prices"
MANIFEST_PATH = PRICES_DIR / "manifest.json"


@dataclass(frozen=True)
class PriceHistory:
    ticker: str
    prices: pd.Series  # adjusted close, indexed by date, in the ticker's trading currency
    source: str  # "static" or "live"
    as_of: str | None = None
    currency: str | None = None  # trading currency label (None = unknown); prices are never converted
    data_through: pd.Timestamp | None = None  # data is complete up to this date; None = all years complete


def load_manifest() -> dict:
    if not MANIFEST_PATH.exists():
        return {"tickers": {}}
    return json.loads(MANIFEST_PATH.read_text())


def static_tickers() -> list[str]:
    return sorted(load_manifest().get("tickers", {}))


def load_static_prices(ticker: str) -> PriceHistory | None:
    ticker = ticker.upper()
    meta = load_manifest().get("tickers", {}).get(ticker)
    path = PRICES_DIR / f"{ticker}.csv"
    if meta is None or not path.exists():
        return None
    frame = pd.read_csv(path, parse_dates=["date"])
    series = frame.set_index("date")["close"].astype(float).sort_index()
    cutoff = load_manifest().get("cutoff") or meta.get("last_date")
    return PriceHistory(
        ticker,
        series,
        "static",
        as_of=cutoff,
        currency=meta.get("currency"),
        data_through=pd.Timestamp(cutoff) if cutoff else series.index.max(),
    )


def currency_label(ticker: str) -> str | None:
    """CAD for Canadian listings; None (unknown) otherwise. A label only, nothing is converted."""
    return "CAD" if ticker.upper().endswith(CANADIAN_SUFFIXES) else None


def covers(prices: pd.Series, start_year: int, end_year: int) -> bool:
    if prices.empty:
        return False
    return prices.index.min().year <= start_year and prices.index.max().year >= end_year


def close_series(history: pd.DataFrame) -> pd.Series:
    """Extract a single Close series from a yfinance download (handles MultiIndex columns)."""
    close = history["Close"]
    if isinstance(close, pd.DataFrame):
        close = close.iloc[:, 0]
    close = close.dropna().astype(float)
    close.index = pd.to_datetime(close.index)
    return close.sort_index()


@lru_cache(maxsize=32)
def download_adjusted_close(ticker: str, start: str, end: str) -> pd.Series:
    yf = importlib.import_module("yfinance")
    history = yf.download(ticker, start=start, end=end, auto_adjust=True, progress=False)
    if history is None or history.empty:
        raise ValueError(f"No market data returned for {ticker} between {start} and {end}.")
    if "Close" not in history.columns.get_level_values(0):
        raise ValueError(f"Market data for {ticker} is missing a Close column.")
    return close_series(history)


def get_price_history(ticker: str, start_year: int, end_year: int) -> PriceHistory:
    """Return the whole series from ONE source: the bundled file if it covers every requested
    year, otherwise a full Yahoo download. Never splices the two, because Yahoo rewrites adjusted
    closes back through history whenever a dividend is paid, so a splice would show a jump."""
    ticker = ticker.upper().strip()
    if not ticker:
        raise ValueError("Enter a ticker symbol.")
    static = load_static_prices(ticker)
    if static is not None and covers(static.prices, start_year, end_year):
        return static
    try:
        prices = download_adjusted_close(ticker, f"{start_year}-01-01", f"{end_year + 1}-01-01")
    except Exception as error:
        if static is not None:
            raise ValueError(
                f"Bundled data for {ticker} covers {static.prices.index.min().year}-"
                f"{static.prices.index.max().year}, and the live Yahoo Finance fetch failed: {error}"
            ) from error
        raise ValueError(f"Could not fetch {ticker} from Yahoo Finance: {error}") from error
    today = pd.Timestamp.today().normalize()
    data_through = pd.Timestamp(year=end_year, month=12, day=31) if end_year < today.year else prices.index.max()
    return PriceHistory(ticker, prices, "live", currency=currency_label(ticker), data_through=data_through)
