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
