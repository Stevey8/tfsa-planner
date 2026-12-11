"""Headless tests of the Streamlit app (Streamlit AppTest), grouped by the screen they check."""

import json
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

APP_PATH = str(Path(__file__).resolve().parent.parent / "app.py")

LIVE_MODES = [
    "Baseline",
    "Baseline (late start)",
    "Baseline comparison",
    "TFSA room by year",
    "Custom history (beta)",
    "Future projection (beta)",
]
SIDEBAR_NOTE = "Open the sidebar to set your profile or pick a demo profile."
WITHDRAWAL_NOTE = "Assumes no withdrawals."
BETA_NOTE = "Beta: this mode works, but its inputs and results may still change."
# The grey notes under each mode's title (the room page is plain reference).
MODE_NOTES = {
    "Baseline": [SIDEBAR_NOTE, WITHDRAWAL_NOTE],
    "Baseline (late start)": [SIDEBAR_NOTE],
    "Baseline comparison": [],
    "Custom history (beta)": [SIDEBAR_NOTE, BETA_NOTE],
    "Future projection (beta)": [SIDEBAR_NOTE, BETA_NOTE],
}
WIP = ["(WIP) Probabilistic projection", "(WIP) Portfolio", "(WIP) Withdrawals"]
BUNDLED_HELP = "Bundled offline data: SPY, QQQ, NVDA, RY.TO (TSX), XIU.TO (TSX)."


@pytest.fixture
def app():
    at = AppTest.from_file(APP_PATH, default_timeout=60)
    at.run()
    assert not at.exception
    # A local data/person.json (gitignored) is listed first. Every test starts from "Demo: early career"
    # (born 1998, eligible 2016, late start Sep 2019) so results match on a developer machine and in CI.
    if at.selectbox(key="profile").value != "demo_early_career":
        at.selectbox(key="profile").select("demo_early_career").run()
        assert not at.exception
    return at


def select_mode(at: AppTest, mode: str) -> AppTest:
    at.selectbox(key="mode").select(mode).run()
    assert not at.exception
    return at


def run_mode(at: AppTest, mode: str) -> AppTest:
    select_mode(at, mode)
    if at.button:
        at.button[0].click().run()
        assert not at.exception
    return at


def money(value: str) -> float:
    return float(value.replace("C$", "").replace(",", ""))


def decode(values):
    """Plotly may send arrays base64-encoded ({"dtype": ..., "bdata": ...})."""
    if isinstance(values, dict):
        import base64

        import numpy as np

        return np.frombuffer(base64.b64decode(values["bdata"]), dtype=values["dtype"]).tolist()
    return values


# --- landing page and sidebar ---


def test_landing_page_text(app):
    captions = [c.value for c in app.caption]
    assert any("CAD" in c and "Not financial advice" in c for c in captions)
    intro = " ".join(m.value for m in app.markdown)
    assert "What would your Canadian TFSA be worth" in intro
    assert "Compare two start dates" not in intro
    assert "For a later start, open the sidebar and pick the Baseline (late start) mode." in captions
    assert not any(c.startswith("Bundled offline data") for c in captions)  # moved into the Ticker tooltip


def test_first_eligible_year_tooltip(app):
    field = next(n for n in app.sidebar.number_input if n.label == "First eligible contribution year")
    rule = field.help
    assert not any("became a Canadian resident" in c.value for c in app.sidebar.caption)  # tooltip only
    assert "whichever is later" in rule
    assert "1. the year you turned 18 (e.g. 2016 if born in 1998" in rule
    assert "if both are earlier, your first eligible year is 2009" in rule
    assert "official CRA limits through 2027" in rule and "C\\$7,500/year" in rule


def test_profile_names_are_short_with_details_below(app):
    labels = app.sidebar.selectbox(key="profile").options  # AppTest reports the displayed labels
    assert all(len(label) <= 40 and "turned" not in label for label in labels)
    details = " ".join(c.value for c in app.sidebar.caption)
    assert "Born 1998 · 18 in 2016" in details and "Started investing: Sep 2019" in details


# --- mode dropdown ---


def test_mode_dropdown_order(app):
    assert app.selectbox(key="mode").options == LIVE_MODES + WIP
    assert app.sidebar.selectbox(key="mode").value == "Baseline"
    assert not app.selectbox(key="mode").help  # no tooltip: the greyed-out (WIP) labels speak for themselves


@pytest.mark.parametrize("wip", WIP)
def test_wip_modes_cannot_be_opened(app, wip):
    select_mode(app, "Baseline comparison")
    app.selectbox(key="mode").select(wip).run()
    assert not app.exception
    assert app.selectbox(key="mode").value == "Baseline comparison"
    assert any("coming soon" in t.value for t in app.toast)


def test_wip_greying_css_targets_only_the_mode_dropdown(app):
    css = next(h.proto.body for h in app.get("html") if "stSelectboxVirtualDropdown" in h.proto.body)
    assert '.st-key-mode input[aria-expanded="true"]' in css
    wip_positions = [(LIVE_MODES + WIP).index(w) for w in WIP]
    assert all(f'li[id$="val-{i}"]' in css for i in wip_positions)  # the WIP options, listed last
    assert "pointer-events: none" in css


@pytest.mark.parametrize("mode", list(MODE_NOTES))
def test_every_planning_mode_runs_with_its_notes(app, mode):
    at = run_mode(app, mode)
    assert not at.error, [e.value for e in at.error]
    notes = [c.value for c in at.main.caption if SIDEBAR_NOTE in c.value or WITHDRAWAL_NOTE in c.value or BETA_NOTE in c.value]
    assert notes == (["  \n".join(MODE_NOTES[mode])] if MODE_NOTES[mode] else [])


def test_end_month_defaults_to_last_complete_month_and_pairs_stay_on_one_line(app):
    # Today's last complete month, capped at the bundled data cutoff (2026-11-30).
    assert app.number_input(key="end_year").value == 2026
    assert app.selectbox(key="end_month").value == 11
    css = next(h.proto.body for h in app.get("html") if "st-key-pair_" in h.proto.body)
    assert "flex-wrap: nowrap" in css


def test_end_past_the_latest_price_says_where_results_stop(app):
    # Dec 2026 is picked while the bundled prices stop at Nov 30, 2026.
    app.selectbox(key="end_month").select(12).run()
    at = run_mode(app, "Baseline")
    assert not at.error, [e.value for e in at.error]
    assert at.metric[0].label == "Final balance (YTD)"
    assert any(
        i.value.startswith("Dec 2026 prices aren't all in yet, so the results stop at the latest price (Nov 30, 2026).")
        for i in at.info
    )
    assert app.number_input(key="end_year").proto.max == 2026  # no end years past the current one


def test_baseline_ending_in_december_is_a_full_final_year(app):
    app.number_input(key="end_year").set_value(2024).run()
    app.selectbox(key="end_month").select(12).run()
    at = run_mode(app, "Baseline")
    assert not at.error, [e.value for e in at.error]
    assert at.metric[0].label == "Final balance" and at.metric[3].label == "2024 return"
    assert not at.info  # no partial-year note


def test_baseline_with_an_earlier_end_month(app):
    app.number_input(key="end_year").set_value(2024).run()
    app.selectbox(key="end_month").select(6).run()
    at = run_mode(app, "Baseline")
    assert not at.error, [e.value for e in at.error]
    assert at.metric[0].label == "Final balance (to Jun 2024)"
    assert at.metric[3].label == "2024 return (to Jun 2024)"
    assert any("2024 stops at the end of Jun (6 of 12 months)" in i.value for i in at.info)
    assert not any("year-to-date" in i.value for i in at.info)


def test_room_reference_page(app):
    at = select_mode(app, "TFSA room by year")
    table = at.dataframe[0].value
    assert table.index.tolist() == list(range(2009, 2028))
    assert table.loc[2009, "annual limit (CAD)"] == "C$5,000"
    assert table.loc[2015, "annual limit (CAD)"] == "C$10,000"
    assert table.loc[2027, "cumulative since 2009 (CAD)"] == "C$116,500"
    note = next(c.value for c in at.caption if c.value.startswith("Official CRA annual limits"))
    assert "2009–2027" in note and "2028 onward: not announced yet." in note
    assert "assumes C\\$7,500/year" in note and "rounded to the nearest \\$500" in note
    assert not at.button and not at.text_input  # reference only


def test_room_page_note_rolls_forward_when_a_new_limit_is_added(app, monkeypatch):
    # Next November CRA announces 2028; adding it to the table is the only edit needed.
    import tfsa_planner.core as core

    monkeypatch.setattr(core, "DEFAULT_TFSA_ROOM", {**core.DEFAULT_TFSA_ROOM, 2028: 8000})
    monkeypatch.setattr(core, "LAST_CONFIRMED_ROOM_YEAR", 2028)
    at = select_mode(app, "TFSA room by year")
    note = next(c.value for c in at.caption if c.value.startswith("Official CRA annual limits"))
    assert "2009–2028" in note and "2029 onward: not announced yet." in note and "2028 onward" not in note
    assert at.dataframe[0].value.index.max() == 2028




# --- Baseline ---


def test_baseline_results_and_chart(app):
    at = run_mode(app, "Baseline")
    assert not at.error, [e.value for e in at.error]
    # Default run is SPY through 2026; bundled data stops 2026-11-30, so 2026 is year-to-date.
    assert at.metric[0].label == "Final balance (YTD)"
    assert at.metric[0].value.startswith("C$") and "." not in at.metric[0].value  # whole dollars
    assert at.metric[2].label.startswith("Avg annual return (Jan ") and at.metric[2].label.endswith("Nov 2026)")
    assert at.metric[2].value.endswith("%")
    assert at.metric[3].label == "2026 return (YTD)"
    assert any("USD" in w.value for w in at.warning)
    layout = json.loads(at.get("plotly_chart")[0].proto.spec)["layout"]
    assert layout["dragmode"] is False  # touch-friendly: no drag-to-zoom
    assert layout["legend"]["orientation"] == "h"


def test_every_ticker_field_has_the_bundled_data_tooltip(app):
    for mode in ["Baseline", "Baseline (late start)", "Baseline comparison"]:
        select_mode(app, mode)
        assert app.text_input, mode
        assert all(t.help.startswith(BUNDLED_HELP) for t in app.text_input), mode


def test_ticker_defaults_to_spy_and_remembers_last_entry(app):
    assert app.text_input(key="ticker").value == "SPY"
    app.text_input(key="ticker").set_value("nvda").run()
    select_mode(app, "Baseline (late start)")
    assert app.text_input(key="ticker").value == "NVDA"
    app.number_input(key="end_year").set_value(2024).run()
    select_mode(app, "Baseline comparison")
    # Model B follows the late-start mode; Model A follows the shared ticker until it gets its own.
    assert app.text_input(key="cmp_b_ticker").value == "NVDA"
    assert app.number_input(key="cmp_b_end").value == 2024
    assert app.text_input(key="cmp_a_ticker").value == "NVDA"
    app.text_input(key="cmp_a_ticker").set_value("QQQ").run()
    app.text_input(key="cmp_b_ticker").set_value("SPY").run()
    assert app.text_input(key="cmp_a_ticker").value == "QQQ"
    select_mode(app, "Baseline")
    assert app.text_input(key="ticker").value == "SPY"


# --- Baseline (late start) ---


def test_late_start_notes(app):
    at = select_mode(app, "Baseline (late start)")
    captions = [c.value for c in at.caption]
    assert not any("Shared with Model B" in c for c in captions)
    note = next(c for c in captions if c.startswith("First contribution:"))
    assert note.split("  \n") == [
        "First contribution: C\\$22,500.00 (all unused room from 2016 through 2019)",
        "Invested in full on the first trading day of Sep 2019.",
        "Every later year: that year's full room is invested on the first trading day of the year.",
    ]


def test_late_start_chart_starts_at_eligible_year(app):
    at = run_mode(app, "Baseline (late start)")
    eligible = at.sidebar.number_input[1].value
    assert at.number_input(key="late_start_year").value > eligible
    spec = json.loads(at.get("plotly_chart")[0].proto.spec)
    assert spec["layout"]["xaxis"]["range"][0] == pytest.approx(eligible - 0.3)
    assert min(min(decode(trace["x"])) for trace in spec["data"]) == eligible


def test_profile_sets_and_resets_late_start(app):
    select_mode(app, "Baseline (late start)")
    app.number_input(key="late_start_year").set_value(2022).run()
    app.selectbox(key="profile").select("demo_recent").run()  # no late_start: January of the first eligible year
    assert app.number_input(key="late_start_year").value == 2024
    assert app.selectbox(key="late_start_month").value == 1
    app.selectbox(key="profile").select("demo_since_2009").run()
    assert app.number_input(key="late_start_year").value == 2014
    assert app.selectbox(key="late_start_month").value == 3


def test_late_start_carries_over_to_comparison(app):
    select_mode(app, "Baseline (late start)")
    app.number_input(key="late_start_year").set_value(2021).run()
    app.selectbox(key="late_start_month").select(5).run()
    select_mode(app, "Future projection (beta)")  # an unrelated mode in between: the value must survive
    select_mode(app, "Baseline comparison")
    assert app.number_input(key="late_start_year").value == 2021
    assert app.selectbox(key="late_start_month").value == 5
    app.number_input(key="late_start_year").set_value(2022).run()  # and back the other way
    select_mode(app, "Baseline (late start)")
    assert app.number_input(key="late_start_year").value == 2022
    assert app.selectbox(key="late_start_month").value == 5


# --- Baseline comparison ---


def test_comparison_layout_and_defaults(app):
    at = select_mode(app, "Baseline comparison")
    assert "Two Baseline runs side by side for easier comparison." in [m.value for m in at.markdown]
    assert [t.key for t in at.text_input] == ["cmp_a_ticker", "cmp_b_ticker"]  # no shared ticker row
    assert not any(n.label == "First eligible year" for n in at.main.number_input)  # both use the sidebar's
    assert not any("shared with" in c.value.lower() for c in at.caption)
    # Model A: on time from the profile's eligible year. Model B: the profile's late start. Both end Nov 2026.
    assert (at.number_input(key="cmp_a_year").value, at.selectbox(key="cmp_a_month").value) == (2016, 1)
    assert (at.number_input(key="late_start_year").value, at.selectbox(key="late_start_month").value) == (2019, 9)
    for model in ("a", "b"):
        assert at.number_input(key=f"cmp_{model}_end").value == 2026
        assert at.selectbox(key=f"cmp_{model}_end_month").value == 11
    note_a = next(c.value for c in at.caption if c.value.startswith("First contribution:"))
    assert "(the room for 2016)" in note_a


def test_comparison_default_run(app):
    at = run_mode(app, "Baseline comparison")
    assert not at.error, [e.value for e in at.error]
    labels = [m.label for m in at.metric]
    assert labels[:3] == ["Model A: final balance (YTD)", "Model B: final balance (YTD)", "Difference (A − B)"]
    returns = at.dataframe[0].value
    assert len(returns) == 2 and returns.index[0].startswith("Model A")
    assert {"period", "avg annual return (time-weighted)", "money-weighted (IRR)", "final year", "final-year return"} <= set(
        returns.columns
    )
    assert returns["final year"].iloc[0] == "2026 (YTD)"
    assert returns["period"].iloc[0].endswith("Nov 2026")


def test_comparison_models_take_their_own_start_and_end(app):
    at = select_mode(app, "Baseline comparison")
    at.number_input(key="cmp_a_end").set_value(2020).run()
    at.selectbox(key="cmp_a_end_month").select(12).run()
    at.number_input(key="late_start_year").set_value(2018).run()
    at.selectbox(key="late_start_month").select(1).run()
    at.button[0].click().run()
    assert not at.exception and not at.error, [e.value for e in at.error]
    contributed = {m.label: money(m.value) for m in at.metric}
    assert contributed["Model A: total contributed"] == 5500 * 3 + 6000 * 2  # 2016-2020 room
    assert at.metric[0].label == "Model A: final balance"  # A ends Dec 2020: a full final year
    table = at.dataframe[1].value
    assert table["year"].min() == 2016 and table["year"].max() == 2026
    assert (table.loc[table["year"] < 2018, "period (B)"] == "Not started").all()
    assert (table.loc[table["year"] > 2020, "period (A)"] == "Not started").all()


def test_comparison_models_take_their_own_tickers_and_end_years(app):
    at = select_mode(app, "Baseline comparison")
    at.text_input(key="cmp_a_ticker").set_value("qqq").run()
    at.number_input(key="cmp_a_end").set_value(2024).run()
    at.selectbox(key="cmp_a_end_month").select(12).run()
    at.text_input(key="cmp_b_ticker").set_value("XIU.TO").run()
    at.button[0].click().run()
    assert not at.exception and not at.error, [e.value for e in at.error]
    returns = at.dataframe[0].value
    assert returns.index[0].startswith("Model A (QQQ,") and returns.index[1].startswith("Model B (XIU.TO,")
    assert returns["final year"].tolist() == ["2024", "2026 (YTD)"]


def test_comparison_notes_are_not_repeated(app):
    at = select_mode(app, "Baseline comparison")
    at.text_input(key="cmp_a_ticker").set_value("QQQ").run()
    at.button[0].click().run()
    sources = [c.value for c in at.caption if c.value.startswith("Prices:")]
    assert len(sources) == len(set(sources)) == 1
    assert len([i for i in at.info if "year-to-date" in i.value]) == 1
    assert sorted(w.value.split()[0] for w in at.warning) == ["QQQ", "SPY"]  # one currency note per ticker


def test_comparison_inputs_survive_mode_switch(app):
    select_mode(app, "Baseline comparison")
    app.number_input(key="cmp_a_year").set_value(2018).run()
    app.selectbox(key="cmp_a_end_month").select(6).run()
    select_mode(app, "Baseline")
    select_mode(app, "Baseline comparison")
    assert app.number_input(key="cmp_a_year").value == 2018
    assert app.selectbox(key="cmp_a_end_month").value == 6


# --- Custom history (beta) and Markdown safety ---


def test_custom_history_defaults_and_example(app):
    from tfsa_planner.core import parse_year_amount_overrides

    at = run_mode(app, "Custom history (beta)")
    assert at.number_input[0].label == "TFSA started"
    assert at.number_input[0].value == at.sidebar.number_input[1].value  # the first eligible year
    example = next(c.value for c in at.caption if c.value.startswith("Example:"))
    assert parse_year_amount_overrides(example.split("`")[1]) == {2021: 3000.0, 2022: 0.0, 2024: 10000.0}


def test_dollar_amounts_are_escaped_in_markdown(app):
    """Two unescaped $ in one Markdown string render the text between them as LaTeX."""
    for mode in ["Baseline (late start)", "TFSA room by year", "Custom history (beta)"]:
        select_mode(app, mode)
        for element in list(app.caption) + list(app.markdown):
            assert "$" not in element.value.replace("\\$", ""), element.value
