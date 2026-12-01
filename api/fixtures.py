"""Golden households exposed as named demo fixtures."""

from __future__ import annotations

from functools import cache
from pathlib import Path
from typing import Any

import yaml

GOLDEN = Path(__file__).resolve().parents[1] / "data" / "golden" / "households.yaml"

# Stable public names for fixtures the monitor and the UI use. Every golden case is also
# reachable by its own ID.
ALIASES = {"cbpp-3person-fy2027": "G01-cbpp-three-person-fy2027"}


@cache
def golden_cases() -> dict[str, dict[str, Any]]:
    cases = yaml.safe_load(GOLDEN.read_text(encoding="utf-8"))["cases"]
    return {case["id"]: case for case in cases}


def fixture(name: str) -> dict[str, Any] | None:
    return golden_cases().get(ALIASES.get(name, name))
