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
    return at


def use_profile(at: AppTest, key: str) -> AppTest:
    at.selectbox(key="profile").select(key).run()
    assert not at.exception
    return at


def show_previews(at: AppTest, on: bool = True) -> AppTest:
    at.toggle(key="show_wip").set_value(on).run()
    assert not at.exception
    return at


def run_mode(at: AppTest, mode: str) -> AppTest:
    if mode.startswith("(WIP) "):
        show_previews(at)
    at.radio(key="mode").set_value(mode).run()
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
    assert any("became a Canadian resident" in c.value for c in app.sidebar.caption)


def test_compare_mode_shows_both_balances(app):
    at = run_mode(app, "Compare: on time vs late start")
    assert not at.error, [e.value for e in at.error]
    labels = [m.label for m in at.metric]
    assert "Cost of starting late" in labels
    assert any(label.startswith("Late start: final balance") for label in labels)
    returns = at.dataframe[0].value
    assert len(returns) == 2 and returns.index[0] == "On time"
    assert {"period", "avg annual return (time-weighted)", "money-weighted (IRR)", "2026 return (YTD)"} <= set(returns.columns)
    assert returns["period"].iloc[0].endswith("Nov 2026")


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
    at = run_mode(app, "(WIP) Custom history")
    eligible = at.sidebar.number_input[1].value
    assert at.number_input[0].label == "TFSA started"
    assert at.number_input[0].value == eligible


@pytest.mark.parametrize(
    "mode",
    [
        "Baseline (late start)",
        "(WIP) Custom history",
        "(WIP) Future projection",
        "(WIP) Probabilistic projection",
        "(WIP) Portfolio",
    ],
)
def test_other_modes_run(app, mode):
    at = run_mode(app, mode)
    assert not at.error, [e.value for e in at.error]


def test_profile_late_start_defaults(app):
    use_profile(app, "demo_early_career")
    app.radio(key="mode").set_value("Baseline (late start)").run()
    assert app.number_input(key="late_start_year").value == 2019
    assert app.selectbox(key="late_start_month").value == 9

    use_profile(app, "demo_recent")  # no late_start: January of the first eligible year
    assert app.number_input(key="late_start_year").value == 2024
    assert app.selectbox(key="late_start_month").value == 1


def test_late_start_carries_over_to_compare_tab(app):
    use_profile(app, "demo_early_career")
    app.radio(key="mode").set_value("Baseline (late start)").run()
    app.number_input(key="late_start_year").set_value(2021).run()
    app.selectbox(key="late_start_month").select(5).run()
    # Visit an unrelated tab in between: the value must survive.
    show_previews(app)
    app.radio(key="mode").set_value("(WIP) Future projection").run()
    app.radio(key="mode").set_value("Compare: on time vs late start").run()
    assert not app.exception
    assert app.number_input(key="late_start_year").value == 2021
    assert app.selectbox(key="late_start_month").value == 5

    # And back the other way.
    app.number_input(key="late_start_year").set_value(2022).run()
    app.radio(key="mode").set_value("Baseline (late start)").run()
    assert app.number_input(key="late_start_year").value == 2022
    assert app.selectbox(key="late_start_month").value == 5


def test_switching_profile_resets_late_start(app):
    use_profile(app, "demo_early_career")
    app.radio(key="mode").set_value("Baseline (late start)").run()
    app.number_input(key="late_start_year").set_value(2022).run()
    use_profile(app, "demo_since_2009")
    assert app.number_input(key="late_start_year").value == 2014
    assert app.selectbox(key="late_start_month").value == 3


LIVE_MODES = ["Baseline", "Baseline (late start)", "Compare: on time vs late start"]


def test_wip_modes_hidden_by_default(app):
    assert app.radio(key="mode").options == LIVE_MODES
    assert app.toggle(key="show_wip").value is False


def test_unfinished_tabs_are_marked_wip(app):
    options = show_previews(app).radio(key="mode").options
    assert options[:3] == LIVE_MODES
    assert len(options) > 3
    assert all(option.startswith("(WIP) ") for option in options[3:])
    assert not any("placeholder" in option.lower() for option in options)


def test_hiding_previews_leaves_wip_mode(app):
    at = run_mode(app, "(WIP) Future projection")
    show_previews(at, on=False)
    assert at.radio(key="mode").value == "Baseline"
    assert at.radio(key="mode").options == LIVE_MODES


def test_preview_query_param_shows_wip_modes():
    at = AppTest.from_file(APP_PATH, default_timeout=60)
    at.query_params["preview"] = "1"
    at.run()
    assert not at.exception
    assert at.toggle(key="show_wip").value is True
    assert "(WIP) Portfolio" in at.radio(key="mode").options


def test_charts_are_touch_friendly(app):
    import json

    at = run_mode(app, "Baseline")
    chart = at.get("plotly_chart")[0].proto
    layout = json.loads(chart.spec)["layout"]
    assert layout["dragmode"] is False
    assert layout["legend"]["orientation"] == "h"


def test_probabilistic_tab_says_in_development(app):
    at = run_mode(app, "(WIP) Probabilistic projection")
    assert any("being developed" in info.value for info in at.info)


def test_overrides_example_parses(app):
    from tfsa_planner.core import parse_year_amount_overrides

    at = run_mode(app, "(WIP) Custom history")
    example = next(c.value for c in at.caption if c.value.startswith("Example:"))
    snippet = example.split("`")[1]
    assert parse_year_amount_overrides(snippet) == {2021: 3000.0, 2022: 0.0, 2024: 10000.0}
