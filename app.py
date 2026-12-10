from __future__ import annotations

import importlib

import pandas as pd
import streamlit as st

from tfsa_planner.core import (
    FIRST_TFSA_YEAR,
    FUTURE_ROOM_ASSUMPTION,
    LAST_CONFIRMED_ROOM_YEAR,
    build_custom_contribution_schedule,
    contribution_room_for_year,
    contribution_schedule_frame,
    first_eligible_year,
    parse_year_amount_overrides,
    project_balance,
    simulate_baseline_investment,
    solve_future_return_for_target,
    solve_historical_annual_return,
)
from tfsa_planner.market_data import get_price_history, static_tickers
from tfsa_planner.profiles import available_profiles


st.set_page_config(page_title="TFSA Planner", page_icon="📈", layout="wide")


def fmt_money(value: float) -> str:
    return f"C${value:,.2f}"


def money_frame(frame: pd.DataFrame, columns: list[str], formatter=fmt_money) -> pd.DataFrame:
    rendered = frame.copy()
    for column in columns:
        if column in rendered.columns:
            rendered[column] = rendered[column].map(formatter)
    return rendered


def display_chart(frame: pd.DataFrame, x: str, y: str, title: str, color: str | None = None) -> None:
    if frame.empty:
        st.info("No data to chart yet.")
        return
    px = importlib.import_module("plotly.express")
    fig = px.line(frame, x=x, y=y, color=color, markers=True, title=title)
    fig.update_layout(height=420)
    st.plotly_chart(fig, use_container_width=True)


FIRST_YEAR_HELP = (
    "First eligible year: the later of the year you turned 18 and the year you became a "
    "Canadian resident (no earlier than 2009)."
)

profiles = available_profiles()
profile_labels = {
    profile.key: f"{profile.name} (local only)" if profile.is_personal else profile.name for profile in profiles
}

st.title("TFSA Planner")
st.write("Deterministic planner for a Canadian TFSA: baseline investing, custom history analysis, and future projections.")
st.caption("For illustration only. Not financial advice.")
st.caption("All amounts are in Canadian dollars (CAD). This version assumes no withdrawals.")

with st.sidebar:
    st.header("Profile")
    profile_key = st.selectbox("Profile", list(profile_labels), format_func=profile_labels.get, key="profile")
    profile = next(item for item in profiles if item.key == profile_key)
    birth_year_input = st.number_input("Birth year", min_value=1900, max_value=2100, value=profile.birth_year, step=1)
    default_first_year = (
        profile.first_eligible_year
        if int(birth_year_input) == profile.birth_year
        else first_eligible_year(int(birth_year_input))
    )
    first_year_input = st.number_input(
        "First eligible contribution year",
        min_value=FIRST_TFSA_YEAR,
        max_value=2100,
        value=default_first_year,
        step=1,
        help=FIRST_YEAR_HELP,
    )
    st.caption(FIRST_YEAR_HELP + " The default assumes you were a resident by 18; change it if you arrived later.")
    st.caption(
        f"Room uses official CRA limits through {LAST_CONFIRMED_ROOM_YEAR}; "
        f"later years assume C${FUTURE_ROOM_ASSUMPTION:,.0f}/year."
    )
    mode = st.selectbox("Mode", ["Baseline", "Custom history", "Future projection", "Portfolio placeholder"], key="mode")


if mode == "Baseline":
    st.subheader("Baseline model")
    c1, c2, c3 = st.columns(3)
    with c1:
        ticker = st.text_input("Ticker", value="SPY").upper().strip()
    with c2:
        start_year = st.number_input(
            "Start year", min_value=FIRST_TFSA_YEAR, max_value=2100, value=int(first_year_input), step=1
        )
    with c3:
        end_year = st.number_input("End year", min_value=1900, max_value=2100, value=2026, step=1)

    st.write("Each year contributes the available TFSA room on the first trading day of the year.")
    st.caption(
        "Bundled offline data: " + ", ".join(static_tickers()) + ". Other tickers are fetched live from Yahoo Finance."
    )
    if st.button("Run baseline simulation", type="primary"):
        try:
            history = get_price_history(ticker, int(start_year), int(end_year))
            frame = simulate_baseline_investment(ticker, int(start_year), int(end_year), price_history=history)
            latest = frame.iloc[-1]
            partial = bool(latest["is_partial_year"])
            full_years = int((~frame["is_partial_year"]).sum())
            metrics = st.columns(4)
            metrics[0].metric("Final balance" + (" (YTD)" if partial else ""), fmt_money(latest["year_end_value"]))
            metrics[1].metric("Total contributions", fmt_money(latest["cumulative_contributions"]))
            return_label = f"{int(latest['year'])} YTD return" if partial else "Latest year return"
            metrics[2].metric(return_label, f"{latest['year_over_year_return'] * 100:,.2f}%")
            metrics[3].metric("Years modeled", f"{full_years} + YTD" if partial else f"{full_years}")

            if history.source == "static":
                st.caption(f"Prices: bundled Yahoo Finance snapshot through {history.as_of}.")
            else:
                st.caption("Prices: fetched live from Yahoo Finance.")
            if partial:
                st.info(
                    f"{int(latest['year'])} is year-to-date ({latest['period'].split('(')[1].rstrip(')')}), "
                    "not a full year. Its return covers only that period and is not annualized."
                )

            currency = history.currency
            if currency != "CAD":
                shown = currency or "the ticker's own trading currency"
                st.warning(
                    f"{ticker} prices are in {shown}, not CAD. Only the ticker's percentage return is applied "
                    "to your CAD contributions; exchange-rate changes are not modelled."
                )
            price_label = currency or "native"
            table = frame[["year", "period", "contribution", "buy_price", "year_end_price", "cumulative_contributions", "year_end_value", "year_over_year_return"]]
            table = money_frame(table, ["buy_price", "year_end_price"], lambda value: f"{value:,.2f} {price_label}")
            table = money_frame(table, ["contribution", "cumulative_contributions", "year_end_value"])
            table = table.rename(
                columns={
                    "buy_price": f"buy_price ({price_label})",
                    "year_end_price": f"year_end_price ({price_label})",
                    "year_end_value": "year_end_value (CAD)",
                }
            )
            st.dataframe(table, use_container_width=True)

            chart_frame = frame[["year", "year_end_value", "cumulative_contributions"]].melt("year", var_name="series", value_name="value")
            display_chart(chart_frame, "year", "value", f"Baseline balance vs contributions for {ticker}", "series")
        except Exception as error:
            st.error(str(error))

elif mode == "Custom history":
    st.subheader("Custom history analysis")
    c1, c2, c3 = st.columns(3)
    with c1:
        start_year = st.number_input("TFSA started", min_value=1900, max_value=2100, value=2023, step=1)
    with c2:
        valuation_year = st.number_input("Valuation year", min_value=1900, max_value=2100, value=2026, step=1)
    with c3:
        today_date = st.date_input("Today's date", value=pd.Timestamp.now().date())

    today_balance = st.number_input("Today's balance (CAD)", min_value=0.0, value=100000.0, step=1000.0)

    opening_mode = st.radio("Opening contribution mode", ["Catch-up room", "Manual opening amount"], horizontal=True)
    annual_mode = st.radio("Annual contribution mode", ["TFSA room", "Manual annual amount"], horizontal=True)
    overrides_raw = st.text_area("Year overrides as JSON", value="{}", height=120)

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
                first_year=int(first_year_input),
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
                st.metric("Today's balance", fmt_money(today_balance))

                st.dataframe(money_frame(analysis_frame, ["amount", "reconstructed_balance"]), use_container_width=True)
                display_chart(analysis_frame, "year", "reconstructed_balance", "Historical balance reconstructed to today")
                st.caption("Today's balance is anchored to today's date. The valuation year only controls how much of the historical growth view you want to display.")
        except Exception as error:
            st.error(str(error))

elif mode == "Future projection":
    st.subheader("Future projection")
    c1, c2, c3 = st.columns(3)
    with c1:
        current_balance = st.number_input("Current balance (CAD)", min_value=0.0, value=100000.0, step=1000.0)
    with c2:
        annual_return = st.number_input("Assumed annual return", value=0.10, step=0.01, format="%.4f")
    with c3:
        years_forward = st.number_input("Years forward", min_value=1, max_value=50, value=10, step=1)

    contribution_mode = st.radio("Future contribution mode", ["TFSA room", "Manual amount"], horizontal=True)
    current_year = int(pd.Timestamp.now().year)
    if contribution_mode == "Manual amount":
        manual_contribution = st.number_input("Annual contribution", min_value=0.0, value=7000.0, step=1000.0)
        contributions = [float(manual_contribution)] * int(years_forward)
    else:
        contributions = [contribution_room_for_year(current_year + i) for i in range(int(years_forward))]

    target_balance = st.number_input("Target balance (CAD)", min_value=0.0, value=250000.0, step=5000.0)

    if st.button("Run projection", type="primary"):
        try:
            frame = project_balance(float(current_balance), float(annual_return), contributions)
            first_year_value = frame.iloc[0]["projected_balance"] if not frame.empty else float(current_balance)
            final_balance = frame.iloc[-1]["projected_balance"] if not frame.empty else float(current_balance)
            st.metric("Projected final balance", fmt_money(final_balance))
            st.metric("Year 1 projected balance", fmt_money(first_year_value))
            display_chart(frame, "year_ahead", "projected_balance", "Projected balance over time")
            st.dataframe(money_frame(frame, ["contribution", "projected_balance"]), use_container_width=True)

            try:
                required_return = solve_future_return_for_target(float(current_balance), contributions, float(target_balance))
                st.metric("Return needed to hit target", f"{required_return * 100:,.2f}%")
            except Exception as error:
                st.warning(f"Could not solve target return: {error}")
        except Exception as error:
            st.error(str(error))

else:
    st.subheader("Portfolio placeholder")
    st.info("This tab is reserved for future multi-asset portfolio logic.")
    st.write("For now, the planner focuses on a single-ticker baseline and deterministic TFSA-level performance math.")

# to run in terminal: `streamlit run app.py`