"""Profile loading.

Privacy model:
- data/person.json is the user's real, personal profile. It is gitignored and only
  ever exists on the user's own machine.
- data/profiles/*.json are fictional demo profiles that are committed and safe to share.
- When no personal profile exists (a fresh clone, CI, or a public deployment),
  only the demo profiles are offered.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from . import DATA_DIR
from .core import FIRST_TFSA_YEAR, first_eligible_year

PERSONAL_PROFILE_PATH = DATA_DIR / "person.json"
DEMO_PROFILES_DIR = DATA_DIR / "profiles"
FALLBACK_BIRTH_YEAR = 1995


@dataclass(frozen=True)
class Profile:
    key: str
    name: str
    birth_year: int
    first_eligible_year: int
    is_personal: bool = False
    late_start_year: int | None = None  # optional: when investing actually started
    late_start_month: int | None = None

    def default_late_start(self) -> tuple[int, int]:
        """(year, month) investing started; January of the first eligible year if not set."""
        if self.late_start_year is None:
            return self.first_eligible_year, 1
        return self.late_start_year, self.late_start_month or 1


def read_profile(path: Path, key: str, is_personal: bool = False) -> Profile:
    raw = json.loads(path.read_text())
    birth_year = int(raw["birth_year"])
    first_year = max(FIRST_TFSA_YEAR, int(raw.get("first_eligible_year", first_eligible_year(birth_year))))
    late_year, late_month = None, None
    late = raw.get("late_start")
    if late is not None:
        late_year, late_month = int(late["year"]), int(late.get("month", 1))
        if late_year < first_year:
            raise ValueError(f"{path.name}: late_start year {late_year} is before the first eligible year {first_year}.")
        if not 1 <= late_month <= 12:
            raise ValueError(f"{path.name}: late_start month must be 1-12, got {late_month}.")
    return Profile(
        key=key,
        name=str(raw.get("name", key)),
        birth_year=birth_year,
        first_eligible_year=first_year,
        is_personal=is_personal,
        late_start_year=late_year,
        late_start_month=late_month,
    )


def available_profiles(
    personal_path: Path = PERSONAL_PROFILE_PATH,
    demo_dir: Path = DEMO_PROFILES_DIR,
) -> list[Profile]:
    """Personal profile first (if present locally), then the committed demo profiles."""
    profiles: list[Profile] = []
    if personal_path.exists():
        profiles.append(read_profile(personal_path, "personal", is_personal=True))
    if demo_dir.exists():
        for path in sorted(demo_dir.glob("*.json")):
            profiles.append(read_profile(path, path.stem))
    if not profiles:
        profiles.append(
            Profile(
                key="fallback",
                name=f"Default (born {FALLBACK_BIRTH_YEAR})",
                birth_year=FALLBACK_BIRTH_YEAR,
                first_eligible_year=first_eligible_year(FALLBACK_BIRTH_YEAR),
            )
        )
    return profiles
