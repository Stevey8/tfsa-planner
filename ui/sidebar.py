"""Sidebar: profile, birth year, first eligible year and the mode picker (with greyed-out WIP modes)."""

from __future__ import annotations

import streamlit as st

from tfsa_planner import core
from tfsa_planner.core import FIRST_TFSA_YEAR, MONTH_NAMES, first_eligible_year
from tfsa_planner.profiles import available_profiles

from .common import md_text
from .inputs import init_shared_inputs, reset_comparison_on_eligibility_change, reset_late_start_on_profile_change

BASELINE = "Baseline"
LATE_START = "Baseline (late start)"
COMPARISON = "Baseline comparison"
ROOM_TABLE = "TFSA room by year"
# Beta: working, but inputs and results may still change.
CUSTOM_HISTORY = "Custom history (beta)"
FUTURE_PROJECTION = "Future projection (beta)"
MAIN_MODES = [BASELINE, LATE_START, COMPARISON, ROOM_TABLE, CUSTOM_HISTORY, FUTURE_PROJECTION]
# Work in progress: listed at the end of the mode dropdown, greyed out and not selectable.
# When one is ready it moves to MAIN_MODES as "(beta)".
WIP_MODES = ["(WIP) Probabilistic projection", "(WIP) Portfolio", "(WIP) Withdrawals"]
MODE_OPTIONS = MAIN_MODES + WIP_MODES


def block_wip_modes() -> None:
    """Keep the previous mode if a WIP option gets picked (e.g. by typing to search or with the keyboard)."""
    picked = st.session_state["mode"]
    if picked in WIP_MODES:
        st.session_state["_wip_picked"] = picked
        st.session_state["mode"] = st.session_state.get("_last_mode", BASELINE)
    else:
        st.session_state["_last_mode"] = picked


def wip_option_css() -> str:
    """Grey out the WIP options while the Mode dropdown is open.

    Streamlit can't disable single options, so this targets the open dropdown's option elements by
    position (their ids end in val-<index>). It applies only to the full, unfiltered list: when the
    user types to search, positions change, and block_wip_modes() is the safeguard.
    """
    last = len(MODE_OPTIONS) - 1
    wip = ", ".join(f'li[id$="val-{MODE_OPTIONS.index(mode)}"]' for mode in WIP_MODES)
    return f"""
    <style>
    body:has(.st-key-mode input[aria-expanded="true"])
      [data-testid="stSelectboxVirtualDropdown"]:has(li[id$="val-{last}"]) :is({wip}) {{
        opacity: 0.45;
        pointer-events: none;
        cursor: default;
    }}
    </style>
    """


def show_wip_toast() -> None:
    """After block_wip_modes() turned a WIP pick away, say why."""
    if "_wip_picked" in st.session_state:
        picked = st.session_state.pop("_wip_picked").removeprefix("(WIP) ")
        st.toast(f"“{picked}” is still in development and coming soon.")


def first_year_rule(birth_year: int) -> str:
    """How the first eligible year is set, one point per line (Markdown)."""
    return (
        "**First eligible year** is whichever is later:\n"
        f"1. the year you turned 18 (e.g. {birth_year + 18} if born in {birth_year}, any month)\n"
        "2. the year you became a Canadian resident\n\n"
        f"The TFSA started in {FIRST_TFSA_YEAR}, so if both are earlier, your first eligible year is {FIRST_TFSA_YEAR}."
    )


def profile_details(profile) -> str:
    late_year, late_month = profile.default_late_start()
    return (
        f"Born {profile.birth_year} · 18 in {profile.birth_year + 18}  \n"
        f"First eligible year: {profile.first_eligible_year}  \n"
        f"Started investing: {MONTH_NAMES[late_month - 1]} {late_year}"
    )


def render_sidebar() -> tuple[int, str]:
    """Draw the sidebar; return (first eligible year, selected mode)."""
    profiles = available_profiles()
    labels = {profile.key: f"{profile.name} (local only)" if profile.is_personal else profile.name for profile in profiles}
    with st.sidebar:
        st.header("Profile")
        profile_key = st.selectbox("Profile", list(labels), format_func=labels.get, key="profile")
        profile = next(item for item in profiles if item.key == profile_key)
        st.caption(profile_details(profile))
        birth_year = int(st.number_input("Birth year", min_value=1900, max_value=2100, value=profile.birth_year, step=1))
        default_first_year = (
            profile.first_eligible_year if birth_year == profile.birth_year else first_eligible_year(birth_year)
        )
        eligible = int(
            st.number_input(
                "First eligible contribution year",
                min_value=FIRST_TFSA_YEAR,
                max_value=2100,
                value=default_first_year,
                step=1,
                help=first_year_rule(birth_year)
                + " The default assumes you were a resident by 18; change it if you arrived later.\n\n"
                + md_text(
                    # Read from the module each run, so newly added CRA limits show up.
                    f"Room uses official CRA limits through {core.LAST_CONFIRMED_ROOM_YEAR}; "
                    f"later years assume C${core.FUTURE_ROOM_ASSUMPTION:,.0f}/year."
                ),
            )
        )
        init_shared_inputs()
        reset_late_start_on_profile_change(profile)
        reset_comparison_on_eligibility_change(profile, eligible)
        mode = st.selectbox("Mode", MODE_OPTIONS, key="mode", on_change=block_wip_modes)
    return eligible, mode
