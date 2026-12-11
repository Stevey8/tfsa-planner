import pandas as pd
import pytest

from tfsa_planner.core import simulate_baseline_investment
from tfsa_planner.market_data import PriceHistory


def monthly_prices(years: range, price=lambda ts: 100.0) -> PriceHistory:
    """First trading day of each month + Dec 31, like the bundled files."""
    dates = [pd.Timestamp(year=y, month=m, day=1) for y in years for m in range(1, 13)]
    dates += [pd.Timestamp(year=y, month=12, day=31) for y in years]
    series = pd.Series({d: price(d) for d in sorted(dates)}, dtype=float)
    return PriceHistory("TEST", series, "static")


def test_late_start_first_contribution_is_catch_up():
    hist = monthly_prices(range(2019, 2026))
    frame = simulate_baseline_investment("TEST", 2023, 2025, price_history=hist, eligible_year=2019)
    # 2019-2022: 6000 x 4, plus 2023: 6500
    assert frame["contribution"].tolist() == [30500, 7000, 7000]
    assert frame["cumulative_contributions"].iloc[-1] == 44500


def test_late_start_in_eligible_january_equals_on_time_baseline():
    hist = monthly_prices(range(2019, 2026), price=lambda d: 100 + d.year - 2019 + d.month / 12)
    on_time = simulate_baseline_investment("TEST", 2019, 2025, price_history=hist)
    same = simulate_baseline_investment("TEST", 2019, 2025, price_history=hist, eligible_year=2019, start_month=1)
    pd.testing.assert_frame_equal(on_time, same)


def test_mid_year_start_buys_in_that_month_and_flags_partial_year():
    hist = monthly_prices(range(2023, 2025))
    frame = simulate_baseline_investment("TEST", 2023, 2024, price_history=hist, eligible_year=2023, start_month=6)
    first = frame.iloc[0]
    assert str(first["buy_date"]) == "2023-06-01"
    assert bool(first["is_partial_year"]) and not bool(first["is_ytd"])
    assert first["year_fraction"] == pytest.approx(7 / 12)
    assert first["period"] == "From Jun (7 of 12 months)"
    assert frame.iloc[1]["period"] == "Full year"


def test_mid_year_start_in_ytd_year():
    hist = monthly_prices(range(2026, 2027))
    series = hist.prices[hist.prices.index <= "2026-11-01"]
    series[pd.Timestamp("2026-11-30")] = 100.0
    hist = PriceHistory("TEST", series.sort_index(), "static", data_through=pd.Timestamp("2026-11-30"))
    frame = simulate_baseline_investment("TEST", 2026, 2026, price_history=hist, eligible_year=2026, start_month=3)
    assert frame.iloc[0]["year_fraction"] == pytest.approx(9 / 12)
    assert frame.iloc[0]["period"] == "Mar to 2026-11-30 (9 of 12 months)"


def test_start_before_eligibility_rejected():
    with pytest.raises(ValueError, match="before the first eligible year"):
        simulate_baseline_investment("TEST", 2018, 2020, price_history=monthly_prices(range(2018, 2021)), eligible_year=2019)


def test_invalid_month_rejected():
    with pytest.raises(ValueError):
        simulate_baseline_investment("TEST", 2020, 2020, price_history=monthly_prices(range(2020, 2021)), start_month=13)


def on_time_and_late(ticker, eligible, late_year, late_month, end_year, price_history=None):
    """The default Baseline comparison: Model A on time, Model B starting late, same eligible year."""
    on_time = simulate_baseline_investment(ticker, eligible, end_year, price_history=price_history, eligible_year=eligible)
    late = simulate_baseline_investment(
        ticker, late_year, end_year, price_history=price_history, eligible_year=eligible, start_month=late_month
    )
    return on_time, late


def test_comparison_same_contributions_and_rising_market_favours_on_time():
    hist = monthly_prices(range(2019, 2026), price=lambda d: 100 * 1.1 ** (d.year - 2019 + (d.month - 1) / 12))
    on_time, late = on_time_and_late("TEST", 2019, 2022, 1, 2025, price_history=hist)
    assert on_time.iloc[-1]["cumulative_contributions"] == late.iloc[-1]["cumulative_contributions"]
    assert on_time.iloc[-1]["year_end_value"] > late.iloc[-1]["year_end_value"]
    assert late["year"].min() == 2022


def test_comparison_on_bundled_spy_with_month_start():
    on_time, late = on_time_and_late("SPY", 2019, 2021, 7, 2025)
    assert str(late.iloc[0]["buy_date"]).startswith("2021-07")
    assert on_time.iloc[-1]["cumulative_contributions"] == late.iloc[-1]["cumulative_contributions"]


# --- average annual return ---

def growth_prices(years: range, rate: float) -> PriceHistory:
    origin = pd.Timestamp(year=years.start, month=1, day=1)
    return monthly_prices(years, price=lambda d: 100 * (1 + rate) ** ((d - origin).days / 365.25))


def test_annualized_returns_match_constant_growth():
    from tfsa_planner.core import annualized_returns

    frame = simulate_baseline_investment("TEST", 2019, 2025, price_history=growth_prices(range(2019, 2026), 0.10))
    result = annualized_returns(frame)
    assert result["years"] == pytest.approx(7)
    assert result["time_weighted"] == pytest.approx(0.10, abs=2e-3)
    assert result["money_weighted"] == pytest.approx(0.10, abs=2e-3)


def test_annualized_period_uses_start_month_and_cutoff():
    from tfsa_planner.core import annualized_returns

    frame = simulate_baseline_investment("SPY", 2021, 2026, eligible_year=2019, start_month=7)
    result = annualized_returns(frame)
    assert result["start_date"].strftime("%Y-%m") == "2021-07"
    assert str(result["end_date"].date()) == "2026-11-30"
    assert result["years"] == pytest.approx(5 + 5 / 12)


def test_money_weighted_differs_from_time_weighted_with_uneven_flows():
    from tfsa_planner.core import annualized_returns

    # Flat for years, then a big gain in the final year: the late, larger money only catches part.
    hist = monthly_prices(range(2019, 2023), price=lambda d: 200.0 if d >= pd.Timestamp("2022-12-31") else 100.0)
    frame = simulate_baseline_investment("TEST", 2019, 2022, price_history=hist)
    result = annualized_returns(frame)
    assert result["time_weighted"] == pytest.approx(2 ** (1 / 4) - 1)
    assert result["money_weighted"] > result["time_weighted"]


# --- end month ---


def test_end_month_values_the_final_year_at_that_month_end():
    from tfsa_planner.core import annualized_returns

    hist = monthly_prices(range(2023, 2025), price=lambda d: 100 + d.month + 12 * (d.year - 2023))
    frame = simulate_baseline_investment("TEST", 2023, 2024, price_history=hist, end_month=6)
    last = frame.iloc[-1]
    assert str(last["valued_through"]) == "2024-06-30"
    assert str(last["year_end_date"]) == "2024-07-01"  # bundled-style data: next month's first trading day
    assert last["year_fraction"] == pytest.approx(6 / 12)
    assert last["period"] == "To 2024-06-30 (6 of 12 months)"
    assert bool(last["is_partial_year"]) and not bool(last["is_ytd"])
    assert str(annualized_returns(frame)["end_date"].date()) == "2024-06-30"


def test_start_and_end_month_in_the_same_year():
    frame = simulate_baseline_investment(
        "TEST", 2024, 2024, price_history=monthly_prices(range(2024, 2025)), start_month=3, end_month=6
    )
    assert frame.iloc[0]["period"] == "Mar to 2024-06-30 (4 of 12 months)"
    with pytest.raises(ValueError, match="end month can't be before the start month"):
        simulate_baseline_investment(
            "TEST", 2024, 2024, price_history=monthly_prices(range(2024, 2025)), start_month=6, end_month=3
        )


def test_month_end_price_prefers_the_last_trading_day_with_daily_data():
    from tfsa_planner.core import month_end_price

    daily = pd.Series({pd.Timestamp("2024-06-27"): 1.0, pd.Timestamp("2024-06-28"): 2.0, pd.Timestamp("2024-07-01"): 3.0})
    assert month_end_price(daily, 2024, 6) == (pd.Timestamp("2024-06-28"), 2.0)


def test_ending_at_the_bundled_cutoff_month_is_year_to_date():
    frame = simulate_baseline_investment("SPY", 2025, 2026, end_month=11)
    last = frame.iloc[-1]
    assert bool(last["is_ytd"]) and last["period"] == "YTD to 2026-11-30 (11 of 12 months)"


def test_an_end_past_the_latest_price_stops_at_the_latest_price():
    # Bundled data ends Nov 30, 2026: Dec 2026 (or a later year) can't be priced yet.
    from tfsa_planner.market_data import get_price_history

    spy = get_price_history("SPY", 2025, 2026)
    for end_year, end_month in [(2026, 12), (2027, 3)]:
        frame = simulate_baseline_investment("SPY", 2025, end_year, end_month=end_month, price_history=spy)
        last = frame.iloc[-1]
        assert int(last["year"]) == 2026 and str(last["valued_through"]) == "2026-11-30"
        assert bool(last["is_ytd"])
        expected = pd.Timestamp(year=end_year, month=end_month, day=1) + pd.offsets.MonthEnd(0)
        assert frame.attrs["requested_end"] == expected.date().isoformat()
    with pytest.raises(ValueError, match="No price data for SPY in 2027 yet"):
        simulate_baseline_investment("SPY", 2027, 2027, price_history=spy)
