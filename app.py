"""TFSA Planner, a Streamlit app. Run with `streamlit run app.py`.

This file only lays out the page; the mode pages live in `ui/` and the calculations in `tfsa_planner/`.
"""

from __future__ import annotations

import streamlit as st

from ui.baseline_modes import render_baseline, render_comparison, render_late_start
from ui.beta_modes import render_custom_history, render_future_projection
from ui.inputs import PAIR_CSS
from ui.reference import render_room_table
from ui.sidebar import (
    BASELINE,
    COMPARISON,
    CUSTOM_HISTORY,
    FUTURE_PROJECTION,
    LATE_START,
    ROOM_TABLE,
    render_sidebar,
    show_wip_toast,
    wip_option_css,
)

MODE_PAGES = {
    BASELINE: render_baseline,
    LATE_START: render_late_start,
    COMPARISON: render_comparison,
    ROOM_TABLE: render_room_table,
    CUSTOM_HISTORY: render_custom_history,
    FUTURE_PROJECTION: render_future_projection,
}

st.set_page_config(page_title="TFSA Planner", page_icon="📈", layout="wide")

st.title("TFSA Planner")
st.write(
    "What would your Canadian TFSA be worth if you had invested your full contribution room in one ticker every year?"
)
st.caption("All amounts are in Canadian dollars (CAD). For illustration only. Not financial advice.")

eligible, mode = render_sidebar()
st.html(wip_option_css() + PAIR_CSS)
show_wip_toast()
MODE_PAGES[mode](eligible)
