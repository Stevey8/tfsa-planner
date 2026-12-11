"""Shared UI helpers: money formatting, charts, mode headers and dates."""

from __future__ import annotations

import importlib

import pandas as pd
import streamlit as st

from tfsa_planner.market_data import load_manifest

SIDEBAR_NOTE = "Open the sidebar to set your profile or pick a demo profile."
WITHDRAWAL_NOTE = "Assumes no withdrawals."
BETA_NOTE = "Beta: this mode works, but its inputs and results may still change."


def fmt_money(value: float) -> str:
    return f"C${value:,.2f}"


def fmt_money_whole(value: float) -> str:
    """Whole dollars for headline st.metric boxes, so they don't get cut off at narrow widths."""
    return f"C${value:,.0f}"


def fmt_pct(value: float) -> str:
    return "n/a" if pd.isna(value) else f"{value * 100:,.2f}%"


def money_frame(frame: pd.DataFrame, columns: list[str], formatter=fmt_money) -> pd.DataFrame:
    rendered = frame.copy()
    for column in columns:
        if column in rendered.columns:
            rendered[column] = rendered[column].map(formatter)
    return rendered


def md_text(text: str) -> str:
    """Escape $ so Markdown doesn't treat text between two amounts as a LaTeX formula."""
    return text.replace("$", "\\$")


def mode_header(title: str, *notes: str) -> None:
    """Mode title, then any small grey notes, one per line."""
    st.subheader(title)
    if notes:
        st.caption("  \n".join(notes))


def display_chart(
    frame: pd.DataFrame, x: str, y: str, title: str, color: str | None = None, x_range: tuple[int, int] | None = None
) -> None:
    if frame.empty:
        st.info("No data to chart yet.")
        return
    px = importlib.import_module("plotly.express")
    fig = px.line(frame, x=x, y=y, color=color, markers=True, title=title)
    fig.update_layout(
        height=420,
        # Legend below the plot so it doesn't squeeze the chart on narrow (phone) screens.
        legend=dict(orientation="h", yanchor="top", y=-0.2, xanchor="left", x=0, title_text=""),
        margin=dict(l=10, r=10, t=60, b=10),
        # No drag-to-zoom: on touch screens it hijacks scrolling. Hover/tap still shows values.
        dragmode=False,
        hovermode="x unified",
    )
    # Short axis titles: long column names get cut off on phone-width screens.
    fig.update_xaxes(title_text=None)
    fig.update_yaxes(title_text="CAD")
    if x_range is not None:
        fig.update_xaxes(range=[x_range[0] - 0.3, x_range[1] + 0.3], dtick=1)
    st.plotly_chart(fig, width="stretch", config={"scrollZoom": False, "displayModeBar": False})


def current_year() -> int:
    """Today's year, checked on every run (a long-running server crosses New Year's).
    Price data can't go past today; planning ahead is Future projection's job."""
    return pd.Timestamp.today().year


def default_end() -> tuple[int, int]:
    """(year, month) of the last complete month (Dec 10, 2026 -> Nov 2026), capped at the bundled data's
    cutoff so the default always runs offline even if the monthly price refresh is late."""
    last = pd.Timestamp.today().normalize().replace(day=1) - pd.Timedelta(days=1)
    try:
        last = min(last, pd.Timestamp(load_manifest()["cutoff"]))
    except (KeyError, OSError, ValueError):
        pass
    return last.year, last.month
