"""Builds explanation lines and attaches the verbatim regulation excerpt from the registry."""

from __future__ import annotations

from functools import cache
from pathlib import Path

import yaml

from recount_engine.params import first_existing
from recount_engine.result import Line
from recount_engine.rules import RULES

# Installed wheel: recount_engine/data/registry.yaml. Source checkout: regs/registry.yaml.
REGISTRY = first_existing(
    Path(__file__).resolve().parent / "data" / "registry.yaml",
    Path(__file__).resolve().parents[2] / "regs" / "registry.yaml",
)


class UnknownExcerpt(KeyError):
    """A rule cites an excerpt ID that is not in the registry."""


@cache
def registry(path: Path = REGISTRY) -> dict[str, str]:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    return {entry["id"]: entry["text"] for entry in data["entries"]}


class Explanation:
    def __init__(self) -> None:
        self.lines: list[Line] = []

    def add(
        self,
        rule_id: str,
        amount_cents: int,
        *,
        param: str | None = None,
        rounding: str | None = None,
        note: str | None = None,
    ) -> int:
        rule = RULES[rule_id]
        excerpts = registry()
        if rule.excerpt_id not in excerpts:
            raise UnknownExcerpt(f"{rule_id} cites {rule.excerpt_id}, which is not in the registry")
        rounding_rule = RULES[rounding] if rounding else None
        self.lines.append(
            Line(
                id=rule.id,
                label=rule.label,
                kind=rule.kind,
                amount_cents=amount_cents,
                rule=rule.citation,
                excerpt_id=rule.excerpt_id,
                excerpt=excerpts[rule.excerpt_id],
                param=param,
                rounding=f"{rounding_rule.id} ({rounding_rule.citation})"
                if rounding_rule
                else None,
                note=note,
            )
        )
        return amount_cents
