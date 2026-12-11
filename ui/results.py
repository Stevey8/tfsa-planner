"""Result displays: headline metrics, notes, tables and charts for Baseline runs and the comparison."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from tfsa_planner.core import MONTH_NAMES, annualized_returns

from .common import display_chart, fmt_money_whole, fmt_pct, money_frame


def partial_suffix(frame: pd.DataFrame) -> str:
    """Label suffix for a final year that stops early: " (YTD)" at the data cutoff, else " (to Jun 2024)"."""
    last = frame.iloc[-1]
    if bool(last["is_ytd"]):
        return " (YTD)"
    through = pd.Timestamp(last["valued_through"])
    return "" if (through.month, through.day) == (12, 31) else f" (to {MONTH_NAMES[through.month - 1]} {through.year})"


def data_notes(history, ticker: str, frame: pd.DataFrame, shown: set[str] | None = None) -> None:
    """Price source, year-to-date and currency notes. Pass a shared `shown` set to skip repeats across models."""
    shown = set() if shown is None else shown

    def once(kind, text: str) -> None:
        if text not in shown:
            shown.add(text)
            kind(text)

    if history.source == "static":
        once(st.caption, f"Prices: bundled Yahoo Finance snapshot through {history.as_of}.")
    else:
        once(st.caption, "Prices: fetched live from Yahoo Finance.")
    latest = frame.iloc[-1]
    # "(11 of 12 months)" from a partial final year's period label; a full year has none.
    months = latest["period"].split("(")[-1].rstrip(")")
    if bool(latest["is_ytd"]):
        through = pd.Timestamp(latest["valued_through"])
        requested = pd.Timestamp(frame.attrs["requested_end"]) if "requested_end" in frame.attrs else None
        cut_short = ""
        if requested is not None and through < requested:
            # e.g. Dec 2026 picked on Dec 10, 2026: December's prices aren't (all) in yet.
            cut_short = (
                f"{MONTH_NAMES[requested.month - 1]} {requested.year} prices aren't all in yet, so the results "
                f"stop at the latest price ({MONTH_NAMES[through.month - 1]} {through.day}, {through.year}). "
            )
        once(
            st.info,
            f"{cut_short}{int(latest['year'])} is year-to-date ({months}), "
            "not a full year. Its return covers only that period and is not annualized.",
        )
    elif partial_suffix(frame):
        through = pd.Timestamp(latest["valued_through"])
        once(
            st.info,
            f"{int(latest['year'])} stops at the end of {MONTH_NAMES[through.month - 1]} ({months}), "
            "not a full year. Its return covers only that period and is not annualized.",
        )
    if history.currency != "CAD":
        shown_currency = history.currency or "the ticker's own trading currency"
        once(
            st.warning,
            f"{ticker} prices are in {shown_currency}, not CAD. Only the ticker's percentage return is applied "
            "to your CAD contributions; exchange-rate changes are not modelled.",
        )


def baseline_table(frame: pd.DataFrame, currency: str | None) -> pd.DataFrame:
    price_label = currency or "native"
    table = frame[["year", "period", "buy_date", "contribution", "buy_price", "year_end_price", "cumulative_contributions", "year_end_value", "year_over_year_return"]]
    table = money_frame(table, ["buy_price", "year_end_price"], lambda value: f"{value:,.2f} {price_label}")
    table = money_frame(table, ["contribution", "cumulative_contributions", "year_end_value"])
    return table.rename(
        columns={
            "buy_price": f"buy_price ({price_label})",
            "year_end_price": f"year_end_price ({price_label})",
            "year_end_value": "year_end_value (CAD)",
        }
    )


def show_baseline_results(
    frame: pd.DataFrame, history, ticker: str, title: str, axis_start_year: int | None = None
) -> None:
    latest = frame.iloc[-1]
    suffix = partial_suffix(frame)
    full_years = int((~frame["is_partial_year"]).sum())
    partial_years = len(frame) - full_years
    annual = annualized_returns(frame)
    period = f"{annual['start_date']:%b %Y} – {annual['end_date']:%b %Y}"
    # Two rows (3 + 2) rather than 5 across: five boxes are too narrow on a laptop with the sidebar open.
    top = st.columns(3)
    top[0].metric("Final balance" + suffix, fmt_money_whole(latest["year_end_value"]))
    top[1].metric("Total contributions", fmt_money_whole(latest["cumulative_contributions"]))
    top[2].metric(f"Avg annual return ({period})", f"{annual['time_weighted'] * 100:,.2f}%")
    bottom = st.columns(3)
    return_label = f"{int(latest['year'])} return" + suffix
    bottom[0].metric(return_label, f"{latest['year_over_year_return'] * 100:,.2f}%")
    bottom[1].metric("Years modeled", f"{full_years} + {partial_years} partial" if partial_years else f"{full_years}")
    st.caption(
        f"Avg annual return is time-weighted: the ticker's compound annual growth over {annual['years']:.2f} years, "
        f"from the first trading day of {annual['start_date']:%b %Y} to {annual['end_date'].date()}. "
        f"Money-weighted (IRR), which accounts for when each contribution went in: {fmt_pct(annual['money_weighted'])}."
    )
    data_notes(history, ticker, frame)
    st.dataframe(baseline_table(frame, history.currency), width="stretch")
    chart_source = frame[["year", "year_end_value", "cumulative_contributions"]]
    first_year = int(frame["year"].min())
    if axis_start_year is not None and axis_start_year < first_year:
        # Years between eligibility and the late start: nothing invested yet, so plot zeros.
        idle = pd.DataFrame({"year": range(axis_start_year, first_year), "year_end_value": 0.0, "cumulative_contributions": 0.0})
        chart_source = pd.concat([idle, chart_source], ignore_index=True)
    chart_frame = chart_source.melt("year", var_name="series", value_name="value")
    x_start = axis_start_year if axis_start_year is not None else first_year
    display_chart(chart_frame, "year", "value", title, "series", x_range=(x_start, int(frame["year"].max())))


def show_comparison_results(models: dict[str, dict]) -> None:
    """Metrics, returns table, notes, chart and year-by-year table for comparison models "A" and "B".
    Each model is a dict with label, ticker, frame (a Baseline result) and history."""
    frame_a, frame_b = models["A"]["frame"], models["B"]["frame"]

    def final(frame: pd.DataFrame, column: str) -> float:
        return float(frame.iloc[-1][column])

    top = st.columns(3)
    top[0].metric(f"Model A: final balance{partial_suffix(frame_a)}", fmt_money_whole(final(frame_a, "year_end_value")))
    top[1].metric(f"Model B: final balance{partial_suffix(frame_b)}", fmt_money_whole(final(frame_b, "year_end_value")))
    top[2].metric(
        "Difference (A − B)",
        fmt_money_whole(final(frame_a, "year_end_value") - final(frame_b, "year_end_value")),
    )
    bottom = st.columns(3)
    bottom[0].metric("Model A: total contributed", fmt_money_whole(final(frame_a, "cumulative_contributions")))
    bottom[1].metric("Model B: total contributed", fmt_money_whole(final(frame_b, "cumulative_contributions")))

    returns_rows = []
    for model in models.values():
        result = model["frame"]
        annual = annualized_returns(result)
        returns_rows.append(
            {
                "model": model["label"],
                "period": f"{annual['start_date']:%b %Y} – {annual['end_date']:%b %Y}",
                "years": round(annual["years"], 2),
                "avg annual return (time-weighted)": fmt_pct(annual["time_weighted"]),
                "money-weighted (IRR)": fmt_pct(annual["money_weighted"]),
                "final year": f"{int(result.iloc[-1]['year'])}{partial_suffix(result)}",
                "final-year return": fmt_pct(float(result.iloc[-1]["year_over_year_return"])),
            }
        )
    st.dataframe(pd.DataFrame(returns_rows).set_index("model"), width="stretch")
    st.caption(
        "Time-weighted: the ticker's compound annual growth from each model's first buy to the end of the data. "
        "Money-weighted (IRR): the annual rate the actual contributions earned, given when each went in."
    )
    shown_notes: set[str] = set()
    for model in models.values():
        data_notes(model["history"], model["ticker"], model["frame"], shown_notes)

    series = []
    for name, model in models.items():
        frame = model["frame"]
        series.append(frame[["year", "year_end_value"]].assign(series=f"Model {name} ({model['ticker']})"))
        series.append(
            frame[["year", "cumulative_contributions"]]
            .rename(columns={"cumulative_contributions": "year_end_value"})
            .assign(series=f"Contributions ({name})")
        )
    chart_title = f"Model A ({models['A']['ticker']}) vs Model B ({models['B']['ticker']})"
    display_chart(pd.concat(series), "year", "year_end_value", chart_title, "series")

    merged = (
        frame_a[["year", "period", "contribution", "year_end_value"]]
        .merge(
            frame_b[["year", "period", "contribution", "year_end_value"]],
            on="year",
            how="outer",
            suffixes=(" (A)", " (B)"),
        )
        .sort_values("year")
        .reset_index(drop=True)
    )
    money_cols = [c for c in merged.columns if c.startswith(("contribution", "year_end_value"))]
    merged[money_cols] = merged[money_cols].fillna(0.0)
    merged[["period (A)", "period (B)"]] = merged[["period (A)", "period (B)"]].fillna("Not started")
    st.dataframe(money_frame(merged, money_cols), width="stretch")
