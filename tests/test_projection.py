import pytest

from tfsa_planner.core import (
    ContributionEvent,
    project_balance,
    solve_future_return_for_target,
    solve_historical_annual_return,
)


def test_project_balance_zero_return_just_sums():
    frame = project_balance(1000, 0.0, [100, 100, 100])
    assert frame["projected_balance"].tolist() == [1100, 1200, 1300]


def test_project_balance_compounds_start_of_year_contributions():
    frame = project_balance(0, 0.10, [1000, 1000])
    assert frame["projected_balance"].iloc[-1] == pytest.approx((1000 * 1.1 + 1000) * 1.1)


def test_future_return_solver_round_trip():
    contributions = [7000.0] * 10
    target = project_balance(50000, 0.07, contributions)["projected_balance"].iloc[-1]
    assert solve_future_return_for_target(50000, contributions, target) == pytest.approx(0.07, abs=1e-6)


def test_future_return_solver_rejects_unreachable_target():
    with pytest.raises(ValueError):
        solve_future_return_for_target(0, [0.0], 1000)


def test_historical_return_solver_round_trip():
    events = [ContributionEvent(2023, 30500), ContributionEvent(2024, 7000), ContributionEvent(2025, 7000)]
    balance = project_balance(0, 0.12, [e.amount for e in events])["projected_balance"].iloc[-1]
    assert solve_historical_annual_return(events, balance, 2025) == pytest.approx(0.12, abs=1e-6)
