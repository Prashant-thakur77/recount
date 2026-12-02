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
from tools.verify.invariants import (
    check_no_adverse_tools,
    check_no_float_money,
    check_params_sources,
    check_registry_ids,
)
from tools.verify.registry_check import check_registry

ALL_CHECKS: dict[str, Check] = {
    "no-attribution": check_no_attribution,
    "constructed-label": check_constructed_label,
    "agent-rules": check_agent_rules,
    "registry": check_registry,
    "no-float-money": check_no_float_money,
    "params-sources": check_params_sources,
    "registry-ids": check_registry_ids,
    "no-adverse-tools": check_no_adverse_tools,
}


def run_all(root: Path) -> dict[str, list[Violation]]:
    return {name: check(root) for name, check in ALL_CHECKS.items()}
