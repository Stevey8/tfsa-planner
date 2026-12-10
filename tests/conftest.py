import pandas as pd
import pytest

from tfsa_planner import market_data


@pytest.fixture(autouse=True)
def no_live_market_data(monkeypatch):
    """Tests must never hit Yahoo Finance: CI has to be offline-safe and deterministic."""

    def blocked(*args, **kwargs):
        raise RuntimeError("Live market data is disabled in tests")

    monkeypatch.setattr(market_data, "download_adjusted_close", blocked)


def make_prices(year_prices: dict[int, tuple[float, float]]) -> pd.Series:
    """Build a price series with one price on Jan 2 and one on Dec 30 of each year."""
    points = {}
    for year, (start_price, end_price) in year_prices.items():
        points[pd.Timestamp(year=year, month=1, day=2)] = start_price
        points[pd.Timestamp(year=year, month=12, day=30)] = end_price
    return pd.Series(points, dtype=float).sort_index()
