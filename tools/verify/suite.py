"""The full set of invariants run by `make verify`."""

from __future__ import annotations

from pathlib import Path

from tools.verify.checks import (
    Check,
    Violation,
    check_agent_rules,
    check_constructed_label,
    check_no_attribution,
)
from tools.verify.registry_check import check_registry

ALL_CHECKS: dict[str, Check] = {
    "no-attribution": check_no_attribution,
    "constructed-label": check_constructed_label,
    "agent-rules": check_agent_rules,
    "registry": check_registry,
}


def run_all(root: Path) -> dict[str, list[Violation]]:
    return {name: check(root) for name, check in ALL_CHECKS.items()}
