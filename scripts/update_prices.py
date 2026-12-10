"""Refresh the bundled price snapshots in data/prices/ from Yahoo Finance.

Usage:
    python scripts/update_prices.py            # refresh every ticker in BUNDLED_TICKERS
    python scripts/update_prices.py SPY XIU.TO # refresh selected tickers only

Writes one CSV per ticker and updates data/prices/manifest.json. Each CSV keeps only
the points the app uses (adjusted close): the first trading day of each month (buy
dates, including mid-year starts) and the last trading day of each year (year-end
values). Daily history is downloaded but never stored, which keeps the files small and
avoids redistributing Yahoo's full price history.

Cutoff rule: data stops at the last day of the most recent COMPLETE month. Run on
2026-12-10 it stops at 2026-11-30; December 2026 only gets added once it's January 2027.
Intended cadence: once a month, early in the month.
"""

from __future__ import annotations

import json
import sys
from datetime import date, timedelta
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

import yfinance as yf  # noqa: E402

from tfsa_planner.market_data import MANIFEST_PATH, PRICES_DIR, close_series  # noqa: E402

START_DATE = "2009-01-01"  # TFSA launch year

BUNDLED_TICKERS: dict[str, dict[str, str]] = {
    # currency = trading currency of the prices (label only; nothing is converted)
    "SPY": {"name": "SPDR S&P 500 ETF Trust", "currency": "USD"},
    "QQQ": {"name": "Invesco QQQ Trust (Nasdaq-100)", "currency": "USD"},
    "NVDA": {"name": "NVIDIA Corporation", "currency": "USD"},
    "XIU.TO": {"name": "iShares S&P/TSX 60 Index ETF", "currency": "CAD"},
    "RY.TO": {"name": "Royal Bank of Canada", "currency": "CAD"},
}


def sampled_points(series):
    """First trading day of each month + last trading day of each year (or the cutoff)."""
    month_firsts = series.groupby([series.index.year, series.index.month]).head(1)
    year_lasts = series.groupby(series.index.year).tail(1)
    keep = series.loc[month_firsts.index.union(year_lasts.index)]
    return keep.sort_index()


def last_complete_month_end(today: date) -> date:
    return today.replace(day=1) - timedelta(days=1)


def refresh(tickers: list[str], today: date | None = None) -> None:
    cutoff = last_complete_month_end(today or date.today())
    PRICES_DIR.mkdir(parents=True, exist_ok=True)
    manifest = json.loads(MANIFEST_PATH.read_text()) if MANIFEST_PATH.exists() else {}
    entries = manifest.get("tickers", {})
    for ticker in tickers:
        info = BUNDLED_TICKERS[ticker]
        end_exclusive = cutoff + timedelta(days=1)
        history = yf.download(ticker, start=START_DATE, end=str(end_exclusive), auto_adjust=True, progress=False)
        if history is None or history.empty:
            raise SystemExit(f"No data returned for {ticker}; manifest left unchanged.")
        series = close_series(history).round(4)
        series = series[series.index.date <= cutoff]
        series = sampled_points(series)
        series.index.name = "date"
        series.rename("close").to_csv(PRICES_DIR / f"{ticker}.csv")
        entries[ticker] = {
            **info,
            "first_date": str(series.index.min().date()),
            "last_date": str(series.index.max().date()),
            "rows": int(len(series)),
        }
        print(f"{ticker}: {len(series)} rows, {entries[ticker]['first_date']} to {entries[ticker]['last_date']}")
    manifest = {
        "source": "Yahoo Finance via yfinance, close adjusted for splits and dividends (auto_adjust=True)",
        "content": "First trading day of each month and last trading day of each year only; the final point stops at the cutoff",
        "terms": "Data from Yahoo Finance, included for illustration only. Not covered by this repo's MIT license.",
        "updated": str(date.today()),
        "cutoff": str(cutoff),
        "tickers": dict(sorted(entries.items())),
    }
    MANIFEST_PATH.write_text(json.dumps(manifest, indent=2) + "\n")


if __name__ == "__main__":
    selected = [arg.upper() for arg in sys.argv[1:]] or list(BUNDLED_TICKERS)
    unknown = [ticker for ticker in selected if ticker not in BUNDLED_TICKERS]
    if unknown:
        raise SystemExit(f"Not in BUNDLED_TICKERS: {', '.join(unknown)}")
    refresh(selected)
