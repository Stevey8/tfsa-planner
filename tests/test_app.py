"""Smoke tests: run the Streamlit app headlessly through every mode."""

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

APP_PATH = str(Path(__file__).resolve().parent.parent / "app.py")


@pytest.fixture
def app():
    at = AppTest.from_file(APP_PATH, default_timeout=60)
    at.run()
    assert not at.exception
    # A local data/person.json (gitignored) is listed first; start every test from the same demo profile
    # so results match on a developer machine and in CI.
    if at.selectbox(key="profile").value != "demo_early_career":
        at.selectbox(key="profile").select("demo_early_career").run()
        assert not at.exception
    return at


def use_profile(at: AppTest, key: str) -> AppTest:
    at.selectbox(key="profile").select(key).run()
    assert not at.exception
    return at


def run_mode(at: AppTest, mode: str) -> AppTest:
    at.selectbox(key="mode").select(mode).run()
    assert not at.exception
    if at.button:
        at.button[0].click().run()
        assert not at.exception
    return at


def test_app_loads_with_cad_notice_and_disclaimer(app):
    assert any("CAD" in caption.value for caption in app.caption)
    assert any("Not financial advice" in caption.value for caption in app.caption)


def test_baseline_mode_runs_on_bundled_data(app):
    at = run_mode(app, "Baseline")
    assert not at.error, [e.value for e in at.error]
    # Default run is SPY through 2026; bundled data stops 2026-11-30, so 2026 is year-to-date.
    assert at.metric[0].label == "Final balance (YTD)"
    assert at.metric[0].value.startswith("C$")
    assert "." not in at.metric[0].value  # whole dollars in headline boxes
    assert at.metric[2].label.startswith("Avg annual return (Jan ") and at.metric[2].label.endswith("Nov 2026)")
    assert at.metric[2].value.endswith("%")
    assert at.metric[3].label == "2026 return (YTD)"
    assert any("USD" in w.value for w in at.warning)


def test_first_eligible_year_help_text(app):
    field = next(n for n in app.sidebar.number_input if n.label == "First eligible contribution year")
    rule = field.help
    assert not any("became a Canadian resident" in c.value for c in app.sidebar.caption)  # tooltip only
    assert "official CRA limits through 2027" in rule and "C\\$7,500/year" in rule
    assert "whichever is later" in rule
    assert "1. the year you turned 18 (e.g. 2016 if born in 1998" in rule  # default demo profile
    assert "if both are earlier, your first eligible year is 2009" in rule


def test_profile_names_are_short_with_details_below(app):
    labels = app.sidebar.selectbox(key="profile").options  # AppTest reports the displayed labels
    assert all(len(label) <= 40 and "turned" not in label for label in labels)
    use_profile(app, "demo_early_career")
    details = " ".join(c.value for c in app.sidebar.caption)
    assert "Born 1998 · 18 in 2016" in details and "Started investing: Sep 2019" in details


def test_intro_is_one_sentence_without_comparison_note(app):
    intro = " ".join(m.value for m in app.markdown)
    assert "What would your Canadian TFSA be worth" in intro
    assert "Compare two start dates" not in intro


@pytest.mark.parametrize(
    "mode", ["Baseline", "Baseline (late start)", "Baseline comparison", "Custom history (beta)", "Future projection (beta)"]
)
def test_every_mode_shows_sidebar_and_withdrawal_notes(app, mode):
    app.selectbox(key="mode").select(mode).run()
    notes = next(c.value for c in app.main.caption if "Assumes no withdrawals" in c.value)
    assert notes.startswith("Open the sidebar to set your profile or pick a demo profile.")


def test_comparison_shows_both_models(app):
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


def test_comparison_defaults_on_time_vs_late_start(app):
    use_profile(app, "demo_early_career")
    app.selectbox(key="mode").select("Baseline comparison").run()
    eligible = app.sidebar.number_input[1].value
    assert app.number_input(key="cmp_a_eligible").value == eligible
    assert app.number_input(key="cmp_a_year").value == eligible
    assert app.selectbox(key="cmp_a_month").value == 1
    assert app.number_input(key="cmp_b_eligible").value == eligible
    assert app.number_input(key="late_start_year").value == 2019  # the profile's late start
    assert app.selectbox(key="late_start_month").value == 9


def test_comparison_models_take_their_own_eligible_years(app):
    at = run_mode(app, "Baseline comparison")
    at.number_input(key="cmp_a_eligible").set_value(2012).run()
    at.number_input(key="cmp_a_year").set_value(2012).run()
    at.number_input(key="cmp_b_eligible").set_value(2018).run()
    at.number_input(key="late_start_year").set_value(2018).run()
    at.selectbox(key="late_start_month").select(1).run()
    at.button[0].click().run()
    assert not at.exception and not at.error
    contributed = {m.label: m.value for m in at.metric}
    # A was eligible earlier, so it has more room and contributes more than B.
    a = float(contributed["Model A: total contributed"].replace("C$", "").replace(",", ""))
    b = float(contributed["Model B: total contributed"].replace("C$", "").replace(",", ""))
    assert a > b
    table = at.dataframe[1].value
    assert table["year"].min() == 2012
    assert (table.loc[table["year"] < 2018, "period (B)"] == "Not started").all()


def test_comparison_inputs_survive_tab_switch(app):
    at = run_mode(app, "Baseline comparison")
    at.number_input(key="cmp_a_eligible").set_value(2011).run()
    at.selectbox(key="mode").select("Baseline").run()
    at.selectbox(key="mode").select("Baseline comparison").run()
    assert at.number_input(key="cmp_a_eligible").value == 2011


def decode(values):
    """Plotly may send arrays base64-encoded ({"dtype": ..., "bdata": ...})."""
    if isinstance(values, dict):
        import base64

        import numpy as np

        return np.frombuffer(base64.b64decode(values["bdata"]), dtype=values["dtype"]).tolist()
    return values


def test_late_start_chart_starts_at_eligible_year(app):
    use_profile(app, "demo_early_career")
    at = run_mode(app, "Baseline (late start)")
    eligible = at.sidebar.number_input[1].value
    late_start = at.number_input(key="late_start_year").value
    assert late_start > eligible
    fig = at.get("plotly_chart")[0].proto.spec
    import json

    spec = json.loads(fig)
    assert spec["layout"]["xaxis"]["range"][0] == pytest.approx(eligible - 0.3)
    assert min(min(decode(trace["x"])) for trace in spec["data"]) == eligible


def test_custom_history_start_defaults_to_eligible_year(app):
    at = run_mode(app, "Custom history (beta)")
    eligible = at.sidebar.number_input[1].value
    assert at.number_input[0].label == "TFSA started"
    assert at.number_input[0].value == eligible


@pytest.mark.parametrize(
    "mode",
    [
        "Baseline (late start)",
        "Custom history (beta)",
        "Future projection (beta)",
    ],
)
def test_other_modes_run(app, mode):
    at = run_mode(app, mode)
    assert not at.error, [e.value for e in at.error]


def test_profile_late_start_defaults(app):
    use_profile(app, "demo_early_career")
    app.selectbox(key="mode").select("Baseline (late start)").run()
    assert app.number_input(key="late_start_year").value == 2019
    assert app.selectbox(key="late_start_month").value == 9

    use_profile(app, "demo_recent")  # no late_start: January of the first eligible year
    assert app.number_input(key="late_start_year").value == 2024
    assert app.selectbox(key="late_start_month").value == 1


def test_late_start_carries_over_to_compare_tab(app):
    use_profile(app, "demo_early_career")
    app.selectbox(key="mode").select("Baseline (late start)").run()
    app.number_input(key="late_start_year").set_value(2021).run()
    app.selectbox(key="late_start_month").select(5).run()
    # Visit an unrelated tab in between: the value must survive.
    app.selectbox(key="mode").select("Future projection (beta)").run()
    app.selectbox(key="mode").select("Baseline comparison").run()
    assert not app.exception
    assert app.number_input(key="late_start_year").value == 2021
    assert app.selectbox(key="late_start_month").value == 5

    # And back the other way.
    app.number_input(key="late_start_year").set_value(2022).run()
    app.selectbox(key="mode").select("Baseline (late start)").run()
    assert app.number_input(key="late_start_year").value == 2022
    assert app.selectbox(key="late_start_month").value == 5


def test_switching_profile_resets_late_start(app):
    use_profile(app, "demo_early_career")
    app.selectbox(key="mode").select("Baseline (late start)").run()
    app.number_input(key="late_start_year").set_value(2022).run()
    use_profile(app, "demo_since_2009")
    assert app.number_input(key="late_start_year").value == 2014
    assert app.selectbox(key="late_start_month").value == 3


LIVE_MODES = [
    "Baseline",
    "Baseline (late start)",
    "Baseline comparison",
    "Custom history (beta)",
    "Future projection (beta)",
]


WIP = ["(WIP) Probabilistic projection", "(WIP) Portfolio", "(WIP) Withdrawals"]


def test_mode_dropdown_lists_wip_modes_last(app):
    assert app.selectbox(key="mode").options == LIVE_MODES + WIP
    assert app.sidebar.selectbox(key="mode").value == "Baseline"


@pytest.mark.parametrize("wip", WIP)
def test_wip_modes_cannot_be_opened(app, wip):
    app.selectbox(key="mode").select("Baseline comparison").run()
    app.selectbox(key="mode").select(wip).run()
    assert not app.exception
    assert app.selectbox(key="mode").value == "Baseline comparison"
    assert any("coming soon" in t.value for t in app.toast)


def test_wip_greying_css_targets_only_the_mode_dropdown(app):
    css = next(h.proto.body for h in app.get("html") if "stSelectboxVirtualDropdown" in h.proto.body)
    assert '.st-key-mode input[aria-expanded="true"]' in css
    assert all(f'li[id$="val-{i}"]' in css for i in (5, 6, 7))  # the WIP options, listed last
    assert "pointer-events: none" in css


def test_beta_modes_say_beta(app):
    for mode in ["Custom history (beta)", "Future projection (beta)"]:
        at = run_mode(app, mode)
        assert any("Beta: this mode works" in c.value for c in at.caption)


def test_charts_are_touch_friendly(app):
    import json

    at = run_mode(app, "Baseline")
    chart = at.get("plotly_chart")[0].proto
    layout = json.loads(chart.spec)["layout"]
    assert layout["dragmode"] is False
    assert layout["legend"]["orientation"] == "h"


def test_overrides_example_parses(app):
    from tfsa_planner.core import parse_year_amount_overrides

    at = run_mode(app, "Custom history (beta)")
    example = next(c.value for c in at.caption if c.value.startswith("Example:"))
    snippet = example.split("`")[1]
    assert parse_year_amount_overrides(snippet) == {2021: 3000.0, 2022: 0.0, 2024: 10000.0}


def test_comparison_models_take_their_own_tickers_and_end_years(app):
    at = run_mode(app, "Baseline comparison")
    at.text_input(key="cmp_a_ticker").set_value("qqq").run()
    at.number_input(key="cmp_a_end").set_value(2024).run()
    at.text_input(key="cmp_b_ticker").set_value("XIU.TO").run()
    at.button[0].click().run()
    assert not at.exception and not at.error, [e.value for e in at.error]
    labels = at.dataframe[0].value.index.tolist()
    assert labels[0].startswith("Model A (QQQ,") and labels[1].startswith("Model B (XIU.TO,")
    assert at.dataframe[0].value["final year"].tolist() == ["2024", "2026 (YTD)"]


def test_ticker_defaults_to_spy_and_remembers_last_entry(app):
    assert app.text_input(key="ticker").value == "SPY"
    app.text_input(key="ticker").set_value("nvda").run()
    app.selectbox(key="mode").select("Baseline (late start)").run()
    assert app.text_input(key="ticker").value == "NVDA"
    app.number_input(key="end_year").set_value(2024).run()
    app.selectbox(key="mode").select("Baseline comparison").run()
    # Model B follows the late-start tab; Model A follows the shared ticker until it gets its own.
    assert app.text_input(key="cmp_b_ticker").value == "NVDA"
    assert app.number_input(key="cmp_b_end").value == 2024
    assert app.text_input(key="cmp_a_ticker").value == "NVDA"
    app.text_input(key="cmp_a_ticker").set_value("QQQ").run()
    app.text_input(key="cmp_b_ticker").set_value("SPY").run()
    assert app.text_input(key="cmp_a_ticker").value == "QQQ"
    app.selectbox(key="mode").select("Baseline").run()
    assert app.text_input(key="ticker").value == "SPY"


def test_comparison_has_no_shared_ticker_row(app):
    app.selectbox(key="mode").select("Baseline comparison").run()
    keys = [t.key for t in app.text_input]
    assert keys == ["cmp_a_ticker", "cmp_b_ticker"]
    assert not any("shared with" in c.value.lower() for c in app.caption)


def test_bundled_tickers_listed_in_order(app):
    caption = next(c.value for c in app.caption if c.value.startswith("Bundled offline data"))
    assert "SPY, QQQ, NVDA, RY.TO (TSX), XIU.TO (TSX)." in caption


def test_late_start_has_no_shared_note_and_baseline_points_to_sidebar(app):
    assert any(c.value == "For a later start, open the sidebar and pick the Baseline (late start) mode." for c in app.caption)
    app.selectbox(key="mode").select("Baseline (late start)").run()
    assert not any("Shared with Model B" in c.value for c in app.caption)


def test_dollar_amounts_are_escaped_in_markdown(app):
    """Two unescaped $ in one Markdown string render the text between them as LaTeX."""
    for mode in ["Baseline (late start)", "Custom history (beta)"]:
        app.selectbox(key="mode").select(mode).run()
        for element in list(app.caption) + list(app.markdown):
            assert "$" not in element.value.replace("\\$", ""), element.value


def test_comparison_notes_are_not_repeated(app):
    at = run_mode(app, "Baseline comparison")
    at.text_input(key="cmp_a_ticker").set_value("QQQ").run()
    at.button[0].click().run()
    captions = [c.value for c in at.caption if c.value.startswith("Prices:")]
    assert len(captions) == len(set(captions)) == 1
    assert len([i for i in at.info if "year-to-date" in i.value]) == 1
    assert sorted(w.value.split()[0] for w in at.warning) == ["QQQ", "SPY"]  # one currency note per ticker


def test_first_contribution_note_is_three_lines(app):
    use_profile(app, "demo_early_career")
    app.selectbox(key="mode").select("Baseline (late start)").run()
    note = next(c.value for c in app.caption if c.value.startswith("First contribution:"))
    lines = note.split("  \n")
    assert lines == [
        "First contribution: C\\$22,500.00 (all unused room from 2016 through 2019)",
        "Invested in full on the first trading day of Sep 2019.",
        "Every later year: that year's full room is invested on the first trading day of the year.",
    ]


def test_comparison_intro_is_one_sentence(app):
    app.selectbox(key="mode").select("Baseline comparison").run()
    assert "Two Baseline runs side by side for easier comparison." in [m.value for m in app.markdown]
    note_a = next(c.value for c in app.caption if c.value.startswith("First contribution:"))
    assert "(the room for 2016)" in note_a  # Model A starts in its eligible year
