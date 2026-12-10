import pytest

from tfsa_planner.core import (
    DEFAULT_TFSA_ROOM,
    FUTURE_ROOM_ASSUMPTION,
    LAST_CONFIRMED_ROOM_YEAR,
    build_custom_contribution_schedule,
    contribution_room_for_year,
    first_eligible_year,
    opening_catch_up_amount,
    parse_year_amount_overrides,
)


@pytest.mark.parametrize(
    ("birth_year", "expected"),
    [(2001, 2019), (1991, 2009), (1970, 2009), (2008, 2026)],
)
def test_first_eligible_year_is_later_of_2009_and_age_18(birth_year, expected):
    assert first_eligible_year(birth_year) == expected


def test_known_cra_limits():
    assert contribution_room_for_year(2009) == 5000
    assert contribution_room_for_year(2015) == 10000
    assert contribution_room_for_year(2023) == 6500
    assert contribution_room_for_year(2026) == 7000
    assert contribution_room_for_year(2027) == 7500


def test_cumulative_room_matches_cra_totals():
    # Cumulative room for someone eligible since 2009: $109,000 in 2026, $116,500 in 2027.
    assert sum(v for y, v in DEFAULT_TFSA_ROOM.items() if y <= 2026) == 109000
    assert sum(v for y, v in DEFAULT_TFSA_ROOM.items() if y <= 2027) == 116500


def test_years_before_tfsa_launch_have_no_room():
    assert contribution_room_for_year(2008) == 0.0
    assert contribution_room_for_year(1990) == 0.0


def test_future_years_held_flat_at_latest_confirmed_limit():
    assert LAST_CONFIRMED_ROOM_YEAR == 2027
    assert FUTURE_ROOM_ASSUMPTION == 7500
    assert contribution_room_for_year(LAST_CONFIRMED_ROOM_YEAR + 1) == FUTURE_ROOM_ASSUMPTION
    assert contribution_room_for_year(2040) == FUTURE_ROOM_ASSUMPTION


def test_assumption_overrides_win():
    assert contribution_room_for_year(2028, {2028: 8000}) == 8000
    assert contribution_room_for_year(2020, {"2020": 1}) == 1


def test_opening_catch_up_amount():
    # eligible 2019, opened 2023: 6000 * 4 + 6500
    assert opening_catch_up_amount(2019, 2023) == 30500
    assert opening_catch_up_amount(2019, 2018) == 0.0


def test_schedule_defaults_to_catch_up_then_annual_room():
    schedule = build_custom_contribution_schedule(first_year=2019, start_year=2023, end_year=2025)
    assert [(e.year, e.amount) for e in schedule] == [(2023, 30500), (2024, 7000), (2025, 7000)]


def test_schedule_manual_amounts_and_overrides():
    schedule = build_custom_contribution_schedule(
        first_year=2019,
        start_year=2023,
        end_year=2026,
        opening_amount=1000,
        annual_amount=2000,
        overrides={2025: 0},
    )
    assert [e.amount for e in schedule] == [1000, 2000, 0, 2000]


def test_schedule_empty_when_start_after_end():
    assert build_custom_contribution_schedule(first_year=2019, start_year=2026, end_year=2025) == []


def test_parse_overrides():
    assert parse_year_amount_overrides('{"2024": 7000, "2025": "500"}') == {2024: 7000.0, 2025: 500.0}
    assert parse_year_amount_overrides("   ") == {}
    with pytest.raises(ValueError):
        parse_year_amount_overrides("[1, 2]")
    with pytest.raises(ValueError):
        parse_year_amount_overrides("{not json")
