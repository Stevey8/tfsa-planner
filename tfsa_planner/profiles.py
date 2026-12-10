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


def read_profile(path: Path, key: str, is_personal: bool = False) -> Profile:
    raw = json.loads(path.read_text())
    birth_year = int(raw["birth_year"])
    first_year = int(raw.get("first_eligible_year", first_eligible_year(birth_year)))
    return Profile(
        key=key,
        name=str(raw.get("name", key)),
        birth_year=birth_year,
        first_eligible_year=max(FIRST_TFSA_YEAR, first_year),
        is_personal=is_personal,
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
