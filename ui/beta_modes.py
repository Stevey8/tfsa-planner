"""Beta mode pages: Custom history and Future projection. They work, but inputs and results may change."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from tfsa_planner.core import (
    build_custom_contribution_schedule,
    contribution_room_for_year,
    contribution_schedule_frame,
    parse_year_amount_overrides,
    project_balance,
    solve_future_return_for_target,
    solve_historical_annual_return,
)

from .common import BETA_NOTE, SIDEBAR_NOTE, current_year, display_chart, fmt_money_whole, mode_header, money_frame

OVERRIDES_HELP = (
    'A JSON object of {"year": amount in CAD}. Each entry replaces the contribution the modes above would '
    "use for that year, including the first year. Years not listed keep the default. Use 0 for a year you "
    "skipped. Leave {} for no overrides."
)


def render_custom_history(eligible: int) -> None:
    mode_header("Custom history (beta)", SIDEBAR_NOTE, BETA_NOTE)
    c1, c2, c3 = st.columns(3)
    with c1:
        start_year = st.number_input(
            "TFSA started", min_value=eligible, max_value=2100, value=eligible, step=1, help="Can't be before your first eligible year."
        )
    with c2:
        valuation_year = st.number_input("Valuation year", min_value=1900, max_value=2100, value=current_year(), step=1)
    with c3:
        today_date = st.date_input("Today's date", value=pd.Timestamp.now().date())

    today_balance = st.number_input("Today's balance (CAD)", min_value=0.0, value=100000.0, step=1000.0)

    opening_mode = st.radio("Opening contribution mode", ["Catch-up room", "Manual opening amount"], horizontal=True)
    annual_mode = st.radio("Annual contribution mode", ["TFSA room", "Manual annual amount"], horizontal=True)
    overrides_raw = st.text_area("Year overrides as JSON", value="{}", height=120, help=OVERRIDES_HELP)
    st.caption(
        'Example: `{"2021": 3000, "2022": 0, "2024": 10000}` means you contributed C\\$3,000 in 2021, '
        "skipped 2022, and put in C\\$10,000 in 2024 (e.g. room carried over from 2022). "
        "Years are in quotes; amounts are plain numbers in CAD, without \\$ or commas."
    )

    opening_amount = None
    annual_amount = None
    if opening_mode == "Manual opening amount":
        opening_amount = st.number_input("Opening amount", min_value=0.0, value=0.0, step=1000.0)
    if annual_mode == "Manual annual amount":
        annual_amount = st.number_input("Annual amount", min_value=0.0, value=7000.0, step=1000.0)

    if st.button("Analyze history", type="primary"):
        try:
            overrides = parse_year_amount_overrides(overrides_raw)
            today_year = int(pd.Timestamp(today_date).year)
            schedule = build_custom_contribution_schedule(
                first_year=eligible,
                start_year=int(start_year),
                end_year=today_year,
                opening_amount=opening_amount,
                annual_amount=annual_amount,
                overrides=overrides,
            )
            schedule_frame = contribution_schedule_frame(schedule)
            if schedule_frame.empty:
                st.warning("No contribution schedule could be built.")
            else:
                implied_return = solve_historical_annual_return(schedule, float(today_balance), today_year)
                reconstructed = project_balance(0.0, implied_return, [event.amount for event in schedule])
                analysis_frame = schedule_frame.copy()
                analysis_frame["reconstructed_balance"] = reconstructed["projected_balance"].values
                analysis_frame = analysis_frame[analysis_frame["year"] <= int(valuation_year)]

                st.metric("Implied annual return", f"{implied_return * 100:,.2f}%")
                st.metric("Today's balance", fmt_money_whole(today_balance))

                st.dataframe(money_frame(analysis_frame, ["amount", "reconstructed_balance"]), width="stretch")
                display_chart(analysis_frame, "year", "reconstructed_balance", "Historical balance reconstructed to today")
                st.caption("Today's balance is anchored to today's date. The valuation year only controls how much of the historical growth view you want to display.")
        except Exception as error:
            st.error(str(error))


def render_future_projection(eligible: int) -> None:
    mode_header("Future projection (beta)", SIDEBAR_NOTE, BETA_NOTE)
    c1, c2, c3 = st.columns(3)
    with c1:
        current_balance = st.number_input("Current balance (CAD)", min_value=0.0, value=100000.0, step=1000.0)
    with c2:
        annual_return = st.number_input("Assumed annual return", value=0.10, step=0.01, format="%.4f")
    with c3:
        years_forward = st.number_input("Years forward", min_value=1, max_value=50, value=10, step=1)

    contribution_mode = st.radio("Future contribution mode", ["TFSA room", "Manual amount"], horizontal=True)
    this_year = current_year()
    if contribution_mode == "Manual amount":
        manual_contribution = st.number_input("Annual contribution", min_value=0.0, value=7000.0, step=1000.0)
        contributions = [float(manual_contribution)] * int(years_forward)
    else:
        contributions = [contribution_room_for_year(this_year + i) for i in range(int(years_forward))]

    target_balance = st.number_input("Target balance (CAD)", min_value=0.0, value=250000.0, step=5000.0)

    if st.button("Run projection", type="primary"):
        try:
            frame = project_balance(float(current_balance), float(annual_return), contributions)
            first_year_value = frame.iloc[0]["projected_balance"] if not frame.empty else float(current_balance)
            final_balance = frame.iloc[-1]["projected_balance"] if not frame.empty else float(current_balance)
            st.metric("Projected final balance", fmt_money_whole(final_balance))
            st.metric("Year 1 projected balance", fmt_money_whole(first_year_value))
            display_chart(frame, "year_ahead", "projected_balance", "Projected balance over time")
            st.dataframe(money_frame(frame, ["contribution", "projected_balance"]), width="stretch")

            try:
                required_return = solve_future_return_for_target(float(current_balance), contributions, float(target_balance))
                st.metric("Return needed to hit target", f"{required_return * 100:,.2f}%")
            except Exception as error:
                st.warning(f"Could not solve target return: {error}")
        except Exception as error:
            st.error(str(error))
