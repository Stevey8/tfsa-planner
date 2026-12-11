"""Inputs that remember their values across modes.

Streamlit drops a widget's state when its mode isn't shown, so values that must survive mode switches
live in "shadow" session keys (prefixed with _) and are copied into the widgets on each run.
Baseline (late start) and Model B of Baseline comparison share the late start, ticker and end date;
Baseline shares the ticker and end date too, so whatever was entered last becomes the default.
"""

from __future__ import annotations

import streamlit as st

from tfsa_planner.core import MONTH_NAMES, opening_catch_up_amount
from tfsa_planner.market_data import static_tickers

from .common import current_year, default_end, fmt_money, md_text

DEFAULT_TICKER = "SPY"
# Bundled tickers in display order; Toronto-listed ones are labelled (TSX).
BUNDLED_ORDER = ["SPY", "QQQ", "NVDA", "RY.TO", "XIU.TO"]
LATE_YEAR_KEY, LATE_MONTH_KEY = "late_start_year", "late_start_month"

PAIR_CSS = """
<style>
/* Year | month pairs stay on one line, even on a phone (Streamlit stacks columns below ~640px). */
[class*="st-key-pair_"] [data-testid="stHorizontalBlock"] { flex-wrap: nowrap !important; gap: 0.75rem; }
[class*="st-key-pair_"] [data-testid="stColumn"] { min-width: 0 !important; width: auto !important; flex: 1 1 0 !important; }
</style>
"""


def init_shared_inputs() -> None:
    end_year, end_month = default_end()
    st.session_state.setdefault("_ticker", DEFAULT_TICKER)
    st.session_state.setdefault("_end_year", end_year)
    st.session_state.setdefault("_end_month", end_month)


def reset_late_start_on_profile_change(profile) -> None:
    marker = (profile.key, profile.birth_year, profile.first_eligible_year)
    if st.session_state.get("_late_profile") != marker:
        st.session_state["_late_profile"] = marker
        st.session_state["_late_year"], st.session_state["_late_month"] = profile.default_late_start()


def reset_comparison_on_eligibility_change(profile, eligible: int) -> None:
    """Model A starts on time: January of the sidebar's first eligible year."""
    marker = (profile.key, eligible)
    if st.session_state.get("_cmp_marker") != marker:
        st.session_state["_cmp_marker"] = marker
        st.session_state["_cmp_a_year"], st.session_state["_cmp_a_month"] = eligible, 1


def remember(key: str, shadow: str) -> None:
    st.session_state[shadow] = st.session_state[key]


def bundled_tickers_help() -> str:
    bundled = static_tickers()
    ordered = [t for t in BUNDLED_ORDER if t in bundled] + sorted(t for t in bundled if t not in BUNDLED_ORDER)
    labels = [f"{t} (TSX)" if t.endswith(".TO") else t for t in ordered]
    return "Bundled offline data: " + ", ".join(labels) + ". Other tickers are fetched live from Yahoo Finance."


def remember_ticker(key: str, shadow: str) -> None:
    st.session_state[shadow] = st.session_state[key].upper().strip()


def persisted_ticker(key: str, shadow: str, fallback: str = "_ticker") -> str:
    """Ticker input that remembers the last value. With no value of its own yet, shows the shared ticker."""
    st.session_state[key] = st.session_state.get(shadow) or st.session_state[fallback]
    return (
        st.text_input("Ticker", key=key, help=bundled_tickers_help(), on_change=remember_ticker, args=(key, shadow))
        .upper()
        .strip()
    )


def persisted_year(
    label: str, key: str, shadow: str, min_value: int, max_value: int, help: str | None = None, fallback: str | None = None
) -> int:
    stored = st.session_state.get(shadow)
    if stored is None and fallback is not None:
        stored = st.session_state[fallback]
    st.session_state[key] = min(max(int(stored), min_value), max_value)
    return int(
        st.number_input(
            label, min_value=min_value, max_value=max_value, step=1, key=key, help=help,
            on_change=remember, args=(key, shadow),
        )
    )


def persisted_month(label: str, key: str, shadow: str, min_month: int = 1, fallback: str | None = None) -> int:
    stored = st.session_state.get(shadow)
    if stored is None and fallback is not None:
        stored = st.session_state[fallback]
    st.session_state[key] = max(int(stored), min_month)
    return int(
        st.selectbox(
            label, list(range(min_month, 13)), format_func=lambda m: MONTH_NAMES[m - 1], key=key,
            on_change=remember, args=(key, shadow),
        )
    )


def pair(key: str):
    """Two side-by-side columns that don't stack on narrow screens (see PAIR_CSS)."""
    with st.container(key=f"pair_{key}"):
        return st.columns(2)


def start_inputs(row: str, year_key: str, month_key: str, shadow: str, min_year: int) -> tuple[int, int]:
    """Start year | start month on one line; `shadow` is the prefix of the _year/_month session keys."""
    c1, c2 = pair(row)
    with c1:
        year = persisted_year("Start year", year_key, f"{shadow}_year", min_year, max(min_year, current_year()))
    with c2:
        month = persisted_month("Start month", month_key, f"{shadow}_month")
    return year, month


def end_inputs(
    row: str, year_key: str, month_key: str, shadow: str, start_year: int, start_month: int, fallback: str | None = None
) -> tuple[int, int]:
    """End year | end month on one line, never before the start. `fallback` names shared shadows to follow
    until this pair has values of its own."""
    c1, c2 = pair(row)
    with c1:
        year = persisted_year(
            "End year", year_key, f"{shadow}_year", start_year, max(start_year, current_year()),
            fallback=fallback and f"{fallback}_year",
        )
    with c2:
        month = persisted_month(
            "End month", month_key, f"{shadow}_month", start_month if year == start_year else 1,
            fallback=fallback and f"{fallback}_month",
        )
    return year, month


def first_contribution_caption(eligible: int, start_year: int, start_month: int) -> None:
    catch_up = opening_catch_up_amount(eligible, start_year)
    room = f"the room for {eligible}" if start_year == eligible else f"all unused room from {eligible} through {start_year}"
    st.caption(
        md_text(
            f"First contribution: {fmt_money(catch_up)} ({room})  \n"
            f"Invested in full on the first trading day of {MONTH_NAMES[start_month - 1]} {start_year}.  \n"
            "Every later year: that year's full room is invested on the first trading day of the year."
        )
    )


def comparison_model_inputs(name: str, eligible: int) -> tuple[str, int, int, int, int]:
    """Ticker, start year/month and end year/month for one comparison model (both use the sidebar's
    first eligible year). Model B shares its values with Baseline (late start); Model A keeps its own,
    following the shared ticker and end until it is given its own."""
    prefix = f"cmp_{name.lower()}"
    st.markdown(f"**Model {name}**")
    if name == "B":
        ticker = persisted_ticker(f"{prefix}_ticker", "_ticker")
        start_year, start_month = start_inputs(f"{prefix}_start", LATE_YEAR_KEY, LATE_MONTH_KEY, "_late", eligible)
        end_year, end_month = end_inputs(
            f"{prefix}_end", f"{prefix}_end", f"{prefix}_end_month", "_end", start_year, start_month
        )
    else:
        ticker = persisted_ticker(f"{prefix}_ticker", f"_{prefix}_ticker")
        start_year, start_month = start_inputs(f"{prefix}_start", f"{prefix}_year", f"{prefix}_month", f"_{prefix}", eligible)
        end_year, end_month = end_inputs(
            f"{prefix}_end", f"{prefix}_end", f"{prefix}_end_month", f"_{prefix}_end", start_year, start_month, "_end"
        )
    first_contribution_caption(eligible, start_year, start_month)
    return ticker, start_year, start_month, end_year, end_month
