import sys
from datetime import date
from pathlib import Path

import pandas as pd
import pytest

from tfsa_planner.core import simulate_baseline_investment
from tfsa_planner.market_data import PriceHistory, get_price_history, load_manifest, load_static_prices, static_tickers

from conftest import make_prices

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
from update_prices import last_complete_month_end  # noqa: E402

EXPECTED_STATIC = {"SPY", "QQQ", "NVDA", "XIU.TO", "RY.TO"}


def test_bundled_tickers_present():
    assert set(static_tickers()) == EXPECTED_STATIC


@pytest.mark.parametrize("ticker", sorted(EXPECTED_STATIC))
def test_static_csv_is_clean(ticker):
    history = load_static_prices(ticker)
    prices = history.prices
    assert history.source == "static"
    assert prices.index.is_monotonic_increasing
    assert prices.index.min().year == 2009
    assert (prices > 0).all()
    assert not prices.isna().any()
    # Only the first trading day of each month + the last trading day of each year are bundled.
    assert prices.groupby(prices.index.year).size().max() <= 13
    assert prices.groupby([prices.index.year, prices.index.month]).size().max() <= 2
    assert set(prices.index.year) == set(range(2009, 2027))


@pytest.mark.parametrize("ticker", sorted(EXPECTED_STATIC))
def test_static_csv_respects_month_end_cutoff(ticker):
    cutoff = pd.Timestamp(load_manifest()["cutoff"])
    assert (cutoff + pd.Timedelta(days=1)).day == 1, "cutoff must be the last day of a month"
    assert load_static_prices(ticker).prices.index.max() <= cutoff


@pytest.mark.parametrize(
    ("today", "expected"),
    [
        (date(2026, 12, 10), date(2026, 11, 30)),
        (date(2027, 1, 1), date(2026, 12, 31)),
        (date(2028, 3, 15), date(2028, 2, 29)),
    ],
)
def test_last_complete_month_end(today, expected):
    assert last_complete_month_end(today) == expected


def test_get_price_history_uses_static_when_covered():
    assert get_price_history("spy", 2019, 2025).source == "static"


def test_get_price_history_reports_failure_when_live_needed():
    # The conftest fixture blocks live downloads, so an unknown ticker must fail cleanly.
    with pytest.raises(ValueError, match="Yahoo Finance"):
        get_price_history("NOTATICKER", 2019, 2025)


def history(prices):
    return PriceHistory("TEST", prices, "static")


def test_baseline_flat_price_value_equals_contributions():
    prices = make_prices({2024: (10, 10), 2025: (10, 10)})
    frame = simulate_baseline_investment("TEST", 2024, 2025, price_history=history(prices))
    assert frame["year_end_value"].tolist() == pytest.approx([7000, 14000])
    assert frame["cumulative_contributions"].tolist() == [7000, 14000]


def test_baseline_price_doubling():
    prices = make_prices({2024: (10, 20)})
    frame = simulate_baseline_investment("TEST", 2024, 2024, price_history=history(prices))
    assert frame["year_end_value"].iloc[0] == pytest.approx(14000)
    assert frame["year_over_year_return"].iloc[0] == pytest.approx(1.0)


def test_baseline_compounds_across_years():
    prices = make_prices({2024: (100, 110), 2025: (110, 121)})
    frame = simulate_baseline_investment("TEST", 2024, 2025, price_history=history(prices))
    assert frame["year_end_value"].iloc[-1] == pytest.approx(7000 * 1.21 + 7000 * 1.1)


def test_baseline_on_bundled_spy_data():
    frame = simulate_baseline_investment("SPY", 2019, 2025)
    assert frame["cumulative_contributions"].iloc[-1] == 6000 * 4 + 6500 + 7000 * 2
    assert frame["year_end_value"].iloc[-1] > frame["cumulative_contributions"].iloc[-1]


# --- currency labels (labels only, nothing converted) ---

def test_manifest_records_trading_currency():
    tickers = load_manifest()["tickers"]
    assert {t: tickers[t]["currency"] for t in EXPECTED_STATIC} == {
        "SPY": "USD", "QQQ": "USD", "NVDA": "USD", "XIU.TO": "CAD", "RY.TO": "CAD"
    }
    assert load_static_prices("SPY").currency == "USD"


# --- one source per series, never spliced ---

def fake_live(monkeypatch, series):
    from tfsa_planner import market_data

    monkeypatch.setattr(market_data, "download_adjusted_close", lambda *args: series)


def test_live_fallback_returns_whole_series_without_splicing(monkeypatch):
    live = make_prices({2025: (1.0, 2.0), 2026: (3.0, 4.0), 2027: (5.0, 6.0)})
    fake_live(monkeypatch, live)
    # Bundled SPY ends in 2026, so 2027 forces the live path: every point must come from Yahoo.
    result = get_price_history("SPY", 2025, 2027)
    assert result.source == "live"
    pd.testing.assert_series_equal(result.prices, live)


def test_live_currency_label(monkeypatch):
    fake_live(monkeypatch, make_prices({2020: (1.0, 2.0)}))
    assert get_price_history("ENB.TO", 2020, 2020).currency == "CAD"
    assert get_price_history("AAPL", 2020, 2020).currency is None


def test_live_past_year_counts_as_complete(monkeypatch):
    fake_live(monkeypatch, make_prices({2020: (1.0, 2.0)}))  # last point Dec 30
    assert get_price_history("AAPL", 2020, 2020).data_through == pd.Timestamp("2020-12-31")


# --- partial (year-to-date) final year ---

def test_partial_final_year_is_flagged_as_ytd():
    prices = make_prices({2025: (10, 11), 2026: (11, 12)})
    prices = prices[prices.index < "2026-12-01"]
    prices[pd.Timestamp("2026-11-30")] = 12.0
    hist = PriceHistory("TEST", prices.sort_index(), "static", data_through=pd.Timestamp("2026-11-30"))
    frame = simulate_baseline_investment("TEST", 2025, 2026, price_history=hist)
    assert frame["is_partial_year"].tolist() == [False, True]
    assert frame["year_fraction"].iloc[-1] == pytest.approx(11 / 12)
    assert frame["period"].iloc[-1] == "YTD to 2026-11-30 (11 of 12 months)"
    assert frame["period"].iloc[0] == "Full year"


def test_complete_years_not_flagged_without_cutoff():
    frame = simulate_baseline_investment("TEST", 2024, 2025, price_history=history(make_prices({2024: (1, 1), 2025: (1, 1)})))
    assert not frame["is_partial_year"].any()


def test_bundled_2026_is_ytd_through_cutoff():
    frame = simulate_baseline_investment("SPY", 2025, 2026)
    last = frame.iloc[-1]
    assert bool(last["is_partial_year"]) and last["year_fraction"] == pytest.approx(11 / 12)
    assert str(last["year_end_date"]) == "2026-11-30"
    assert not frame.iloc[0]["is_partial_year"]
