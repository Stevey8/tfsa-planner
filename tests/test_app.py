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
    assert at.metric[2].label == "2026 YTD return"
    assert any("USD" in w.value for w in at.warning)


def test_first_eligible_year_help_text(app):
    assert any("became a Canadian resident" in c.value for c in app.sidebar.caption)


@pytest.mark.parametrize("mode", ["Custom history", "Future projection", "Portfolio placeholder"])
def test_other_modes_run(app, mode):
    at = run_mode(app, mode)
    assert not at.error, [e.value for e in at.error]
