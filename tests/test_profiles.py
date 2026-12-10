import json
import subprocess
from pathlib import Path

import pytest

from tfsa_planner.profiles import DEMO_PROFILES_DIR, PERSONAL_PROFILE_PATH, available_profiles

REPO_ROOT = Path(__file__).resolve().parent.parent


def write(path: Path, data: dict) -> Path:
    path.write_text(json.dumps(data))
    return path


def test_demo_profiles_only_when_no_personal_profile(tmp_path):
    demo_dir = tmp_path / "profiles"
    demo_dir.mkdir()
    write(demo_dir / "a.json", {"name": "Demo A", "birth_year": 1985})
    profiles = available_profiles(personal_path=tmp_path / "missing.json", demo_dir=demo_dir)
    assert [p.name for p in profiles] == ["Demo A"]
    assert profiles[0].first_eligible_year == 2009
    assert not profiles[0].is_personal


def test_personal_profile_listed_first(tmp_path):
    demo_dir = tmp_path / "profiles"
    demo_dir.mkdir()
    write(demo_dir / "a.json", {"name": "Demo A", "birth_year": 1985})
    personal = write(tmp_path / "person.json", {"name": "Me", "birth_year": 2000})
    profiles = available_profiles(personal_path=personal, demo_dir=demo_dir)
    assert profiles[0].is_personal and profiles[0].first_eligible_year == 2018
    assert len(profiles) == 2


def test_fallback_when_nothing_exists(tmp_path):
    profiles = available_profiles(personal_path=tmp_path / "x.json", demo_dir=tmp_path / "none")
    assert len(profiles) == 1


def test_committed_demo_profiles_are_valid():
    profiles = available_profiles(personal_path=Path("/nonexistent"), demo_dir=DEMO_PROFILES_DIR)
    assert len(profiles) >= 1
    assert all(p.name.startswith("Demo") for p in profiles)


def test_personal_profile_is_gitignored():
    try:
        result = subprocess.run(
            ["git", "check-ignore", "-q", str(PERSONAL_PROFILE_PATH)], cwd=REPO_ROOT, capture_output=True
        )
    except FileNotFoundError:
        pytest.skip("git not available")
    assert result.returncode == 0, "data/person.json must stay in .gitignore"


def test_late_start_parsed_and_defaulted(tmp_path):
    from tfsa_planner.profiles import read_profile

    with_late = read_profile(write(tmp_path / "a.json", {"birth_year": 2001, "late_start": {"year": 2023, "month": 2}}), "a")
    assert with_late.default_late_start() == (2023, 2)
    without = read_profile(write(tmp_path / "b.json", {"birth_year": 2001}), "b")
    assert without.late_start_year is None
    assert without.default_late_start() == (2019, 1)


@pytest.mark.parametrize(
    "late", [{"year": 2018, "month": 1}, {"year": 2023, "month": 13}], ids=["before-eligible", "bad-month"]
)
def test_invalid_late_start_rejected(tmp_path, late):
    from tfsa_planner.profiles import read_profile

    with pytest.raises(ValueError):
        read_profile(write(tmp_path / "c.json", {"birth_year": 2001, "late_start": late}), "c")


def test_committed_profiles_late_start_setup():
    from tfsa_planner.profiles import read_profile

    demos = {p.key: p for p in available_profiles(personal_path=Path("/nonexistent"), demo_dir=DEMO_PROFILES_DIR)}
    assert demos["demo_since_2009"].default_late_start() == (2014, 3)
    assert demos["demo_early_career"].default_late_start() == (2019, 9)
    # At least one profile has no late start: it begins in January of its first eligible year.
    assert demos["demo_recent"].late_start_year is None
    assert demos["demo_recent"].default_late_start() == (2024, 1)
    example = read_profile(PERSONAL_PROFILE_PATH.parent / "person.example.json", "example")
    assert example.default_late_start() == (2017, 5)
