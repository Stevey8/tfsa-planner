"""Mode pages built on the Baseline simulation: Baseline, Baseline (late start) and Baseline comparison."""

from __future__ import annotations

import streamlit as st

from tfsa_planner.core import MONTH_NAMES, simulate_baseline_investment
from tfsa_planner.market_data import get_price_history

from .common import SIDEBAR_NOTE, WITHDRAWAL_NOTE, mode_header
from .inputs import (
    LATE_MONTH_KEY,
    LATE_YEAR_KEY,
    comparison_model_inputs,
    end_inputs,
    first_contribution_caption,
    persisted_ticker,
    start_inputs,
)
from .results import show_baseline_results, show_comparison_results


def render_baseline(eligible: int) -> None:
    mode_header("Baseline: invest from your first eligible year", SIDEBAR_NOTE, WITHDRAWAL_NOTE)
    ticker = persisted_ticker("ticker", "_ticker")
    end_year, end_month = end_inputs("baseline_end", "end_year", "end_month", "_end", eligible, 1)
    st.write(
        f"Starts in your first eligible year ({eligible}) and invests each year's full TFSA room on the "
        "first trading day of January."
    )
    st.caption("For a later start, open the sidebar and pick the Baseline (late start) mode.")
    if st.button("Run baseline simulation", type="primary"):
        try:
            history = get_price_history(ticker, eligible, end_year)
            frame = simulate_baseline_investment(
                ticker, eligible, end_year, price_history=history, eligible_year=eligible, end_month=end_month
            )
            show_baseline_results(frame, history, ticker, f"Baseline balance vs contributions for {ticker}")
        except Exception as error:
            st.error(str(error))


def render_late_start(eligible: int) -> None:
    mode_header("Baseline (late start): eligible earlier, started investing later", SIDEBAR_NOTE)
    ticker = persisted_ticker("ticker", "_ticker")
    start_year, start_month = start_inputs("late_start", LATE_YEAR_KEY, LATE_MONTH_KEY, "_late", eligible)
    end_year, end_month = end_inputs("late_end", "end_year", "end_month", "_end", start_year, start_month)
    first_contribution_caption(eligible, start_year, start_month)
    if st.button("Run late-start simulation", type="primary"):
        try:
            history = get_price_history(ticker, start_year, end_year)
            frame = simulate_baseline_investment(
                ticker,
                start_year,
                end_year,
                price_history=history,
                eligible_year=eligible,
                start_month=start_month,
                end_month=end_month,
            )
            show_baseline_results(
                frame,
                history,
                ticker,
                f"Late start ({MONTH_NAMES[start_month - 1]} {start_year}) for {ticker}",
                axis_start_year=eligible,
            )
        except Exception as error:
            st.error(str(error))


def render_comparison(eligible: int) -> None:
    mode_header("Baseline comparison")
    st.write("Two Baseline runs side by side for easier comparison.")
    col_a, col_b = st.columns(2)
    with col_a:
        inputs_a = comparison_model_inputs("A", eligible)
    with col_b:
        inputs_b = comparison_model_inputs("B", eligible)
    if st.button("Run comparison", type="primary"):
        try:
            models = {}
            for name, (ticker, year, month, end, end_month) in {"A": inputs_a, "B": inputs_b}.items():
                history = get_price_history(ticker, year, end)
                frame = simulate_baseline_investment(
                    ticker,
                    year,
                    end,
                    price_history=history,
                    eligible_year=eligible,
                    start_month=month,
                    end_month=end_month,
                )
                label = f"Model {name} ({ticker}, {MONTH_NAMES[month - 1]} {year} – {MONTH_NAMES[end_month - 1]} {end})"
                models[name] = {"label": label, "ticker": ticker, "frame": frame, "history": history}
            show_comparison_results(models)
        except Exception as error:
            st.error(str(error))
