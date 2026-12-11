from __future__ import annotations

import importlib

import pandas as pd
import streamlit as st

from tfsa_planner.core import (
    DEFAULT_TFSA_ROOM,
    FIRST_TFSA_YEAR,
    FUTURE_ROOM_ASSUMPTION,
    LAST_CONFIRMED_ROOM_YEAR,
    MONTH_NAMES,
    annualized_returns,
    build_custom_contribution_schedule,
    contribution_room_for_year,
    contribution_schedule_frame,
    first_eligible_year,
    opening_catch_up_amount,
    parse_year_amount_overrides,
    project_balance,
    simulate_baseline_investment,
    solve_future_return_for_target,
    solve_historical_annual_return,
)
from tfsa_planner.market_data import get_price_history, load_manifest, static_tickers
from tfsa_planner.profiles import available_profiles


st.set_page_config(page_title="TFSA Planner", page_icon="📈", layout="wide")


def fmt_money(value: float) -> str:
    return f"C${value:,.2f}"


def fmt_money_whole(value: float) -> str:
    """Whole dollars for headline st.metric boxes, so they don't get cut off at narrow widths."""
    return f"C${value:,.0f}"


def money_frame(frame: pd.DataFrame, columns: list[str], formatter=fmt_money) -> pd.DataFrame:
    rendered = frame.copy()
    for column in columns:
        if column in rendered.columns:
            rendered[column] = rendered[column].map(formatter)
    return rendered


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


def default_end() -> tuple[int, int]:
    """(year, month) of the last complete month (Dec 10, 2026 -> Nov 2026), capped at the bundled data's
    cutoff so the default always runs offline even if the monthly price refresh is late."""
    last = pd.Timestamp.today().normalize().replace(day=1) - pd.Timedelta(days=1)
    try:
        last = min(last, pd.Timestamp(load_manifest()["cutoff"]))
    except (KeyError, OSError, ValueError):
        pass
    return last.year, last.month


# Price data can't go past today; planning ahead is Future projection's job.
CURRENT_YEAR = pd.Timestamp.today().year


def partial_suffix(frame: pd.DataFrame) -> str:
    """Label suffix for a final year that stops early: " (YTD)" at the data cutoff, else " (to Jun 2024)"."""
    last = frame.iloc[-1]
    if bool(last["is_ytd"]):
        return " (YTD)"
    through = pd.Timestamp(last["valued_through"])
    return "" if (through.month, through.day) == (12, 31) else f" (to {MONTH_NAMES[through.month - 1]} {through.year})"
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
BETA_NOTE = "Beta: this mode works, but its inputs and results may still change."

OVERRIDES_HELP = (
    'A JSON object of {"year": amount in CAD}. Each entry replaces the contribution the modes above would '
    "use for that year, including the first year. Years not listed keep the default. Use 0 for a year you "
    "skipped. Leave {} for no overrides."
)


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
    money_weighted = annual["money_weighted"]
    mw_text = "n/a" if pd.isna(money_weighted) else f"{money_weighted * 100:,.2f}%"
    st.caption(
        f"Avg annual return is time-weighted: the ticker's compound annual growth over {annual['years']:.2f} years, "
        f"from the first trading day of {annual['start_date']:%b %Y} to {annual['end_date'].date()}. "
        f"Money-weighted (IRR), which accounts for when each contribution went in: {mw_text}."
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


DEFAULT_TICKER = "SPY"
# Bundled tickers in display order; Toronto-listed ones are labelled (TSX).
BUNDLED_ORDER = ["SPY", "QQQ", "NVDA", "RY.TO", "XIU.TO"]


def md_text(text: str) -> str:
    """Escape $ so Markdown doesn't treat text between two amounts as a LaTeX formula."""
    return text.replace("$", "\\$")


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


PAIR_CSS = """
<style>
/* Year | month pairs stay on one line, even on a phone (Streamlit stacks columns below ~640px). */
[class*="st-key-pair_"] [data-testid="stHorizontalBlock"] { flex-wrap: nowrap !important; gap: 0.75rem; }
[class*="st-key-pair_"] [data-testid="stColumn"] { min-width: 0 !important; width: auto !important; flex: 1 1 0 !important; }
</style>
"""


def pair(key: str):
    """Two side-by-side columns that don't stack on narrow screens."""
    with st.container(key=f"pair_{key}"):
        return st.columns(2)


# Streamlit drops a widget's state when its tab isn't shown, so values that must survive tab switches
# live in "shadow" session keys (prefixed with _) and are copied into the widgets on each run.
# Baseline (late start) and Model B of Baseline comparison share the late start, ticker and end year;
# Baseline shares the ticker and end year too, so whatever was entered last becomes the default.
LATE_YEAR_KEY, LATE_MONTH_KEY = "late_start_year", "late_start_month"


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


def start_inputs(row: str, year_key: str, month_key: str, shadow: str, min_year: int) -> tuple[int, int]:
    """Start year | start month on one line; `shadow` is the prefix of the _year/_month session keys."""
    c1, c2 = pair(row)
    with c1:
        year = persisted_year("Start year", year_key, f"{shadow}_year", min_year, max(min_year, CURRENT_YEAR))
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
            "End year", year_key, f"{shadow}_year", start_year, max(start_year, CURRENT_YEAR),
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


def first_year_rule(birth_year: int) -> str:
    """How the first eligible year is set, one point per line (Markdown)."""
    return (
        "**First eligible year** is whichever is later:\n"
        f"1. the year you turned 18 (e.g. {birth_year + 18} if born in {birth_year}, any month)\n"
        "2. the year you became a Canadian resident\n\n"
        f"The TFSA started in {FIRST_TFSA_YEAR}, so if both are earlier, your first eligible year is {FIRST_TFSA_YEAR}."
    )

SIDEBAR_NOTE = "Open the sidebar to set your profile or pick a demo profile."
WITHDRAWAL_NOTE = "Assumes no withdrawals."


def mode_header(title: str, *notes: str) -> None:
    """Mode title, then any small grey notes, one per line."""
    st.subheader(title)
    if notes:
        st.caption("  \n".join(notes))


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


def profile_details(profile) -> str:
    late_year, late_month = profile.default_late_start()
    return (
        f"Born {profile.birth_year} · 18 in {profile.birth_year + 18}  \n"
        f"First eligible year: {profile.first_eligible_year}  \n"
        f"Started investing: {MONTH_NAMES[late_month - 1]} {late_year}"
    )

profiles = available_profiles()
profile_labels = {
    profile.key: f"{profile.name} (local only)" if profile.is_personal else profile.name for profile in profiles
}

st.title("TFSA Planner")
st.write(
    "What would your Canadian TFSA be worth if you had invested your full contribution room in one ticker every year?"
)
st.caption("All amounts are in Canadian dollars (CAD). For illustration only. Not financial advice.")

with st.sidebar:
    st.header("Profile")
    profile_key = st.selectbox("Profile", list(profile_labels), format_func=profile_labels.get, key="profile")
    profile = next(item for item in profiles if item.key == profile_key)
    st.caption(profile_details(profile))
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
        help=first_year_rule(int(birth_year_input))
        + " The default assumes you were a resident by 18; change it if you arrived later.\n\n"
        + md_text(
            f"Room uses official CRA limits through {LAST_CONFIRMED_ROOM_YEAR}; "
            f"later years assume C${FUTURE_ROOM_ASSUMPTION:,.0f}/year."
        ),
    )
    eligible = int(first_year_input)
    init_shared_inputs()
    reset_late_start_on_profile_change(profile)
    reset_comparison_on_eligibility_change(profile, eligible)

    mode = st.selectbox("Mode", MODE_OPTIONS, key="mode", on_change=block_wip_modes)

st.html(wip_option_css() + PAIR_CSS)
if "_wip_picked" in st.session_state:
    picked = st.session_state.pop("_wip_picked").removeprefix("(WIP) ")
    st.toast(f"“{picked}” is still in development and coming soon.")



if mode == BASELINE:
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

elif mode == LATE_START:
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

elif mode == COMPARISON:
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
            frame_a, frame_b = models["A"]["frame"], models["B"]["frame"]

            def final(frame: pd.DataFrame, column: str) -> float:
                return float(frame.iloc[-1][column])

            ytd = partial_suffix

            top = st.columns(3)
            top[0].metric(f"Model A: final balance{ytd(frame_a)}", fmt_money_whole(final(frame_a, "year_end_value")))
            top[1].metric(f"Model B: final balance{ytd(frame_b)}", fmt_money_whole(final(frame_b, "year_end_value")))
            top[2].metric(
                "Difference (A − B)",
                fmt_money_whole(final(frame_a, "year_end_value") - final(frame_b, "year_end_value")),
            )
            bottom = st.columns(3)
            bottom[0].metric("Model A: total contributed", fmt_money_whole(final(frame_a, "cumulative_contributions")))
            bottom[1].metric("Model B: total contributed", fmt_money_whole(final(frame_b, "cumulative_contributions")))

            def pct(value: float) -> str:
                return "n/a" if pd.isna(value) else f"{value * 100:,.2f}%"

            returns_rows = []
            for model in models.values():
                result = model["frame"]
                annual = annualized_returns(result)
                returns_rows.append(
                    {
                        "model": model["label"],
                        "period": f"{annual['start_date']:%b %Y} – {annual['end_date']:%b %Y}",
                        "years": round(annual["years"], 2),
                        "avg annual return (time-weighted)": pct(annual["time_weighted"]),
                        "money-weighted (IRR)": pct(annual["money_weighted"]),
                        "final year": f"{int(result.iloc[-1]['year'])}{ytd(result)}",
                        "final-year return": pct(float(result.iloc[-1]["year_over_year_return"])),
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
        except Exception as error:
            st.error(str(error))

elif mode == ROOM_TABLE:
    st.subheader("TFSA room by year")
    st.caption(room_page_note(LAST_CONFIRMED_ROOM_YEAR, FUTURE_ROOM_ASSUMPTION))
    room = pd.DataFrame(
        {"year": list(DEFAULT_TFSA_ROOM), "annual limit (CAD)": list(DEFAULT_TFSA_ROOM.values())}
    ).sort_values("year")
    room["cumulative since 2009 (CAD)"] = room["annual limit (CAD)"].cumsum()
    room = money_frame(room, ["annual limit (CAD)", "cumulative since 2009 (CAD)"], fmt_money_whole)
    st.dataframe(room.set_index("year"), width="stretch", height=(len(room) + 1) * 35 + 3)

elif mode == CUSTOM_HISTORY:
    mode_header("Custom history (beta)", SIDEBAR_NOTE, BETA_NOTE)
    c1, c2, c3 = st.columns(3)
    with c1:
        start_year = st.number_input(
            "TFSA started", min_value=eligible, max_value=2100, value=eligible, step=1, help="Can't be before your first eligible year."
        )
    with c2:
        valuation_year = st.number_input("Valuation year", min_value=1900, max_value=2100, value=CURRENT_YEAR, step=1)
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
                st.metric("Today's balance", fmt_money_whole(today_balance))

                st.dataframe(money_frame(analysis_frame, ["amount", "reconstructed_balance"]), width="stretch")
                display_chart(analysis_frame, "year", "reconstructed_balance", "Historical balance reconstructed to today")
                st.caption("Today's balance is anchored to today's date. The valuation year only controls how much of the historical growth view you want to display.")
        except Exception as error:
            st.error(str(error))

elif mode == FUTURE_PROJECTION:
    mode_header("Future projection (beta)", SIDEBAR_NOTE, BETA_NOTE)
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

# to run in terminal: `streamlit run app.py`