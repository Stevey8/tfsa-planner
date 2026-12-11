"""Reference pages (no inputs or calculations): TFSA room by year."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from tfsa_planner import core
from tfsa_planner.core import FIRST_TFSA_YEAR

from .common import fmt_money_whole, md_text, money_frame


def room_page_note(last_confirmed: int, assumption: float) -> str:
    """Notes for the room reference page. Built from the last year in the CRA table, so adding next
    year's limit (each November) moves "2028 onward" to "2029 onward" with no text to edit."""
    return md_text(
        f"Official CRA annual limits, {FIRST_TFSA_YEAR}–{last_confirmed}. Unused room carries forward, so "
        f"someone eligible since {FIRST_TFSA_YEAR} has the full total.  \n"
        f"{last_confirmed + 1} onward: not announced yet. CRA sets each year's limit in November of the year "
        "before (indexed to inflation, rounded to the nearest $500). Until then the planner assumes "
        f"C${assumption:,.0f}/year, the latest limit, so results that reach {last_confirmed + 1} or later are estimates."
    )


def render_room_table(eligible: int) -> None:
    st.subheader("TFSA room by year")
    # Read the table from the module each run, so newly added CRA limits show up.
    st.caption(room_page_note(core.LAST_CONFIRMED_ROOM_YEAR, core.FUTURE_ROOM_ASSUMPTION))
    room = pd.DataFrame(
        {"year": list(core.DEFAULT_TFSA_ROOM), "annual limit (CAD)": list(core.DEFAULT_TFSA_ROOM.values())}
    ).sort_values("year")
    room["cumulative since 2009 (CAD)"] = room["annual limit (CAD)"].cumsum()
    room = money_frame(room, ["annual limit (CAD)", "cumulative since 2009 (CAD)"], fmt_money_whole)
    st.dataframe(room.set_index("year"), width="stretch", height=(len(room) + 1) * 35 + 3)
