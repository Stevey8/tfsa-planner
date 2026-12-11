"""Core TFSA math. All money amounts are in Canadian dollars (CAD).

Current version assumes no withdrawals: money only goes in.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd

from .market_data import PriceHistory, get_price_history

FIRST_TFSA_YEAR = 2009

# Official CRA annual TFSA dollar limits (CAD).
DEFAULT_TFSA_ROOM: dict[int, float] = {
    2009: 5000,
    2010: 5000,
    2011: 5000,
    2012: 5000,
    2013: 5500,
    2014: 5500,
    2015: 10000,
    2016: 5500,
    2017: 5500,
    2018: 5500,
    2019: 6000,
    2020: 6000,
    2021: 6000,
    2022: 6000,
    2023: 6500,
    2024: 7000,
    2025: 7000,
    2026: 7000,
    2027: 7500,
}

LAST_CONFIRMED_ROOM_YEAR = max(DEFAULT_TFSA_ROOM)

# Assumed annual room for every year after LAST_CONFIRMED_ROOM_YEAR: held flat at the
# latest confirmed limit. The real limit is indexed to inflation (rounded to the nearest
# $500) and has never been cut by indexation, so this is a conservative floor. CRA
# announces each new limit in November; add it to the table above when it does.
FUTURE_ROOM_ASSUMPTION = float(DEFAULT_TFSA_ROOM[LAST_CONFIRMED_ROOM_YEAR])


@dataclass(frozen=True)
class ContributionEvent:
    year: int
    amount: float


def first_eligible_year(birth_year: int) -> int:
    """The later of the TFSA launch year (2009) and the year the person turns 18."""
    return max(FIRST_TFSA_YEAR, birth_year + 18)


def contribution_room_for_year(year: int, assumptions: dict[int, float] | None = None) -> float:
    """New room for `year`: user override, else the CRA table, else FUTURE_ROOM_ASSUMPTION."""
    if assumptions:
        overrides = {int(key): float(value) for key, value in assumptions.items()}
        if year in overrides:
            return overrides[year]
    if year < FIRST_TFSA_YEAR:
        return 0.0
    if year in DEFAULT_TFSA_ROOM:
        return float(DEFAULT_TFSA_ROOM[year])
    return FUTURE_ROOM_ASSUMPTION


def room_series(start_year: int, end_year: int, assumptions: dict[int, float] | None = None) -> pd.Series:
    years = list(range(start_year, end_year + 1))
    values = [contribution_room_for_year(year, assumptions) for year in years]
    return pd.Series(values, index=years, dtype=float)


def opening_catch_up_amount(first_year: int, start_year: int, assumptions: dict[int, float] | None = None) -> float:
    if start_year < first_year:
        return 0.0
    return float(room_series(first_year, start_year, assumptions).sum())


def build_custom_contribution_schedule(
    first_year: int,
    start_year: int,
    end_year: int,
    opening_amount: float | None = None,
    annual_amount: float | None = None,
    overrides: dict[int, float] | None = None,
    assumptions: dict[int, float] | None = None,
) -> list[ContributionEvent]:
    schedule: list[ContributionEvent] = []
    if start_year > end_year:
        return schedule
    resolved_opening = float(opening_amount) if opening_amount is not None else opening_catch_up_amount(first_year, start_year, assumptions)
    resolved_annual = float(annual_amount) if annual_amount is not None else None
    for year in range(start_year, end_year + 1):
        if overrides and year in overrides:
            amount = float(overrides[year])
        elif year == start_year:
            amount = resolved_opening
        elif resolved_annual is not None:
            amount = resolved_annual
        else:
            amount = contribution_room_for_year(year, assumptions)
        schedule.append(ContributionEvent(year=year, amount=amount))
    return schedule


def parse_year_amount_overrides(raw_text: str) -> dict[int, float]:
    if not raw_text.strip():
        return {}
    parsed = json.loads(raw_text)
    if not isinstance(parsed, dict):
        raise ValueError("Overrides must be a JSON object like {\"2024\": 7000}")
    return {int(key): float(value) for key, value in parsed.items()}


def trading_price_on_or_after(prices: pd.Series, date: pd.Timestamp) -> tuple[pd.Timestamp, float]:
    eligible = prices[prices.index >= date]
    if eligible.empty:
        raise ValueError(f"No price available on or after {date.date()}.")
    price_date = eligible.index[0]
    return price_date, float(eligible.iloc[0])


def year_end_price(prices: pd.Series, year: int) -> tuple[pd.Timestamp, float]:
    year_prices = prices[prices.index.year == year]
    if year_prices.empty:
        raise ValueError(f"No market data available for year {year}.")
    return year_prices.index[-1], float(year_prices.iloc[-1])


def month_end(year: int, month: int) -> pd.Timestamp:
    return pd.Timestamp(year=year, month=month, day=1) + pd.offsets.MonthEnd(0)


def month_end_price(prices: pd.Series, year: int, month: int) -> tuple[pd.Timestamp, float]:
    """Price for valuing a holding at the end of `month`.

    Daily (live) data: the last trading day of the month. Bundled data keeps only the first trading
    day of each month, so the closest price is the first trading day of the next month.
    """
    if month == 12:
        return year_end_price(prices, year)
    end = month_end(year, month)
    near_end = prices[(prices.index <= end) & (prices.index > end - pd.Timedelta(days=6))]
    if not near_end.empty:
        return near_end.index[-1], float(near_end.iloc[-1])
    next_open = prices[(prices.index > end) & (prices.index <= end + pd.Timedelta(days=7))]
    if not next_open.empty:
        return next_open.index[0], float(next_open.iloc[0])
    raise ValueError(f"No price data around the end of {MONTH_NAMES[month - 1]} {year}.")


MONTH_NAMES = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def year_fraction(through: pd.Timestamp) -> float:
    """Share of the calendar year covered up to `through` (Nov 30 -> 11/12)."""
    return (through.month - 1 + through.day / through.days_in_month) / 12


def period_label(start_month: int, partial_end: pd.Timestamp | None, months: float, ytd: bool = True) -> str:
    """Row period. `partial_end` is set when the row stops before Dec 31: at the data cutoff (`ytd`)
    or at a chosen end month."""
    if start_month == 1 and partial_end is None:
        return "Full year"
    count = f"({round(months, 1):g} of 12 months)"
    if partial_end is None:
        return f"From {MONTH_NAMES[start_month - 1]} {count}"
    if start_month == 1:
        return f"{'YTD to' if ytd else 'To'} {partial_end.date()} {count}"
    return f"{MONTH_NAMES[start_month - 1]} to {partial_end.date()} {count}"


def simulate_baseline_investment(
    ticker: str,
    start_year: int,
    end_year: int,
    room_assumptions: dict[int, float] | None = None,
    price_history: PriceHistory | None = None,
    eligible_year: int | None = None,
    start_month: int = 1,
    end_month: int = 12,
) -> pd.DataFrame:
    """Invest TFSA room (CAD) in `ticker` and track the balance year by year.

    - First year (`start_year`, from the first trading day of `start_month`): invests all room
      accumulated from `eligible_year` through `start_year` (the catch-up). With no
      `eligible_year`, or eligible_year == start_year, that is just the start year's room.
    - Every later year: that year's room on the first trading day of January.
    - The final year (`end_year`) is valued at the end of `end_month` (December = a full year).
    - If that end is past the price data (e.g. Dec 2026 before December's prices are in), the run
      stops at the latest price instead. `frame.attrs["requested_end"]` keeps the end that was asked
      for (an ISO date string), so the caller can say so.

    Only the ticker's price return is used: contributions and balances are CAD. A row that
    covers less than a full calendar year (a mid-year start, or data that stops before Dec 31)
    is flagged with its fraction of the year; its return covers only that span and is not
    annualized.
    """
    if start_year > end_year:
        raise ValueError("start_year must be less than or equal to end_year.")
    if not 1 <= start_month <= 12 or not 1 <= end_month <= 12:
        raise ValueError("start_month and end_month must be between 1 and 12.")
    if start_year == end_year and end_month < start_month:
        raise ValueError("The end month can't be before the start month.")
    eligible = start_year if eligible_year is None else int(eligible_year)
    if eligible > start_year:
        raise ValueError(f"Investing can't start ({start_year}) before the first eligible year ({eligible}).")
    history = price_history or get_price_history(ticker, start_year, end_year)
    prices = history.prices
    through = history.data_through
    requested_end = month_end(end_year, end_month)
    if through is not None and through < requested_end:
        # The chosen end is past the latest price: stop there (the final year becomes year-to-date).
        if start_year > through.year:
            raise ValueError(f"No price data for {ticker} in {start_year} yet (latest price: {through.date()}).")
        end_year, end_month = through.year, 12
    shares = 0.0
    rows: list[dict[str, Any]] = []
    cumulative_contributions = 0.0
    for year in range(start_year, end_year + 1):
        if year == start_year:
            contribution = opening_catch_up_amount(eligible, start_year, room_assumptions)
            first_month = start_month
        else:
            contribution = contribution_room_for_year(year, room_assumptions)
            first_month = 1
        buy_date, buy_price = trading_price_on_or_after(prices, pd.Timestamp(year=year, month=first_month, day=1))
        if buy_date.year != year:
            raise ValueError(f"No price data for {ticker} in {MONTH_NAMES[first_month - 1]} {year} or later that year.")
        start_value = shares * buy_price
        shares += contribution / buy_price
        cumulative_contributions += contribution
        stop_month = end_month if year == end_year else 12
        stop = month_end(year, stop_month)
        # Year-to-date: the price data ends inside this year, at or before the chosen end (bundled files
        # stop at the last complete month). Ending at the data's last month is still the latest view.
        is_ytd = through is not None and through.year == year and through <= stop and through < month_end(year, 12)
        if is_ytd or stop_month == 12:
            value_date, end_price = year_end_price(prices, year)
        else:
            value_date, end_price = month_end_price(prices, year, stop_month)
        valued_through = through if is_ytd else stop
        end_value = shares * end_price
        begin_value = start_value + contribution
        yoy_return = np.nan if begin_value == 0 else (end_value - begin_value) / begin_value
        end_fraction = year_fraction(valued_through)
        fraction = end_fraction - (first_month - 1) / 12
        partial_end = valued_through if valued_through.month != 12 or valued_through.day != 31 else None
        rows.append(
            {
                "year": year,
                "contribution": contribution,
                "buy_date": buy_date.date(),
                "buy_price": buy_price,
                "year_end_date": value_date.date(),
                "valued_through": valued_through.date(),
                "year_end_price": end_price,
                "cumulative_contributions": cumulative_contributions,
                "shares": shares,
                "year_end_value": end_value,
                "year_over_year_return": yoy_return,
                "is_partial_year": fraction < 1.0,
                "is_ytd": is_ytd,
                "year_fraction": fraction,
                "period": period_label(first_month, partial_end, fraction * 12, ytd=is_ytd),
            }
        )
    frame = pd.DataFrame(rows)
    frame.attrs["requested_end"] = requested_end.date().isoformat()  # a string, so Streamlit can serialize it
    return frame


def annualized_returns(frame: pd.DataFrame) -> dict[str, Any]:
    """Average annual returns for a Baseline result, over its exact period.

    The period runs from the first buy (first trading day of the start month) to the end of the
    final row: the chosen end month, or the data cutoff if the data stops first.
    Its length in years is the sum of each row's `year_fraction`, so it matches the month-level
    period labels (e.g. Jul 2021 to Nov 2026 = 5 + 5/12 years).

    - time_weighted: the ticker's own compound annual growth over the period (adjusted close,
      first buy to the end). Ignores contribution sizes, so periods compare fairly.
    - money_weighted: the internal rate of return of the actual contributions (each dated on its
      buy date) against the final balance, so it reflects when the money went in.
    """
    if frame.empty:
        raise ValueError("No rows to annualize.")
    first, last = frame.iloc[0], frame.iloc[-1]
    years = float(frame["year_fraction"].sum())
    start_date = pd.Timestamp(first["buy_date"])
    end_date = pd.Timestamp(last["valued_through"])
    growth = float(last["year_end_price"]) / float(first["buy_price"])
    time_weighted = growth ** (1 / years) - 1 if years > 0 else np.nan

    flows = [
        (float(row["contribution"]), (pd.Timestamp(row["buy_date"]) - start_date).days / 365.25)
        for _, row in frame.iterrows()
        if float(row["contribution"]) > 0
    ]
    horizon = (end_date - start_date).days / 365.25
    final_value = float(last["year_end_value"])

    def surplus(rate: float) -> float:
        # Final value minus every contribution grown to the end at `rate`; falls as rate rises.
        return final_value - sum(amount * (1 + rate) ** (horizon - t) for amount, t in flows)

    money_weighted = np.nan
    if flows and horizon > 0 and final_value > 0:
        low, high = -0.99, 10.0
        if surplus(low) >= 0 >= surplus(high):
            for _ in range(200):
                mid = (low + high) / 2
                if surplus(mid) > 0:
                    low = mid
                else:
                    high = mid
            money_weighted = (low + high) / 2

    return {
        "time_weighted": time_weighted,
        "money_weighted": money_weighted,
        "years": years,
        "start_date": start_date,
        "end_date": end_date,
    }


def solve_historical_annual_return(
    contributions: list[ContributionEvent],
    current_balance: float,
    valuation_year: int,
    lower: float = -0.99,
    upper: float = 10.0,
    tolerance: float = 1e-6,
    max_iter: int = 500,
) -> float:
    def future_value(rate: float) -> float:
        value = 0.0
        for event in contributions:
            years = valuation_year - event.year + 1
            if years < 0:
                continue
            value += event.amount * ((1 + rate) ** years)
        return value

    low_value = future_value(lower)
    high_value = future_value(upper)
    if not (low_value <= current_balance <= high_value):
        raise ValueError("Target balance is outside the solvable range for the selected parameters.")
    low, high = lower, upper
    for _ in range(max_iter):
        mid = (low + high) / 2
        mid_value = future_value(mid)
        if abs(mid_value - current_balance) <= tolerance:
            return mid
        if mid_value < current_balance:
            low = mid
        else:
            high = mid
    return (low + high) / 2


def project_balance(current_balance: float, annual_return: float, annual_contributions: list[float]) -> pd.DataFrame:
    rows: list[dict[str, Any]] = []
    balance = float(current_balance)
    for offset, contribution in enumerate(annual_contributions, start=1):
        balance = (balance + float(contribution)) * (1 + annual_return)
        rows.append(
            {
                "year_ahead": offset,
                "contribution": float(contribution),
                "projected_balance": balance,
            }
        )
    return pd.DataFrame(rows)


def solve_future_return_for_target(
    current_balance: float,
    annual_contributions: list[float],
    target_balance: float,
    lower: float = -0.99,
    upper: float = 10.0,
    tolerance: float = 1e-6,
    max_iter: int = 500,
) -> float:
    def final_balance(rate: float) -> float:
        balance = float(current_balance)
        for contribution in annual_contributions:
            balance = (balance + float(contribution)) * (1 + rate)
        return balance

    low_value = final_balance(lower)
    high_value = final_balance(upper)
    if not (low_value <= target_balance <= high_value):
        raise ValueError("Target balance is outside the solvable range for the selected parameters.")
    low, high = lower, upper
    for _ in range(max_iter):
        mid = (low + high) / 2
        mid_value = final_balance(mid)
        if abs(mid_value - target_balance) <= tolerance:
            return mid
        if mid_value < target_balance:
            low = mid
        else:
            high = mid
    return (low + high) / 2


def contribution_schedule_frame(contributions: list[ContributionEvent]) -> pd.DataFrame:
    return pd.DataFrame([event.__dict__ for event in contributions])
