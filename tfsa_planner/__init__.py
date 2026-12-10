"""TFSA Planner: deterministic planning tools for a Canadian TFSA (all amounts in CAD)."""

from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent
REPO_ROOT = PACKAGE_DIR.parent
DATA_DIR = REPO_ROOT / "data"
