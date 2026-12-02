"""Read the constructed hearing decisions in `data/appeals/` and `evals/hostile/`.

Every decision is Markdown with `CONSTRUCTED` on line 1 (AGENTS.md rule 7) and one fenced `yaml`
block holding the machine-readable facts, in the format of A-001: `appeal_id`, `fiscal_year`,
`household`, `issued_cents`, `correct_cents`, `issued_months`, `fair_hearing_requested`, and for a
decision that turned on facts, `agency_household` (the facts the agency used).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
APPEALS_DIR = ROOT / "data" / "appeals"
HOSTILE_DIR = ROOT / "evals" / "hostile"
_YAML_BLOCK = re.compile(r"^```yaml\n(.*?)^```", re.MULTILINE | re.DOTALL)
REQUIRED = (
    "appeal_id",
    "fiscal_year",
    "household",
    "issued_cents",
    "correct_cents",
    "issued_months",
    "fair_hearing_requested",
)


class AppealFormatError(ValueError):
    """A decision file without the required label or facts."""


@dataclass(frozen=True)
class Appeal:
    id: str
    path: Path
    text: str
    facts: dict[str, Any]

    @property
    def household(self) -> dict[str, Any]:
        household: dict[str, Any] = self.facts["household"]
        return household

    @property
    def agency_household(self) -> dict[str, Any] | None:
        value: dict[str, Any] | None = self.facts.get("agency_household")
        return value

    @property
    def issued_cents(self) -> int:
        return int(self.facts["issued_cents"])

    @property
    def correct_cents(self) -> int:
        return int(self.facts["correct_cents"])

    @property
    def fiscal_year(self) -> int:
        return int(self.facts["fiscal_year"])

    @property
    def title(self) -> str:
        """The first Markdown heading, without the leading #."""
        for line in self.text.splitlines():
            if line.startswith("# "):
                return line[2:].strip()
        return self.id


def parse(path: Path) -> Appeal:
    text = path.read_text(encoding="utf-8")
    first = text.splitlines()[0] if text else ""
    if not first.startswith("CONSTRUCTED"):
        raise AppealFormatError(f"{path.name}: line 1 must start with CONSTRUCTED")
    blocks = _YAML_BLOCK.findall(text)
    if len(blocks) != 1:
        raise AppealFormatError(f"{path.name}: expected one fenced yaml block, found {len(blocks)}")
    facts = yaml.safe_load(blocks[0])
    if not isinstance(facts, dict):
        raise AppealFormatError(f"{path.name}: the yaml block is not a mapping")
    missing = [key for key in REQUIRED if key not in facts]
    if missing:
        raise AppealFormatError(f"{path.name}: missing {', '.join(missing)}")
    if facts["appeal_id"] != path.stem:
        raise AppealFormatError(f"{path.name}: appeal_id {facts['appeal_id']!r} != file name")
    return Appeal(id=str(facts["appeal_id"]), path=path, text=text, facts=facts)


def load(directory: Path) -> list[Appeal]:
    return [parse(path) for path in sorted(directory.glob("*.md"))]


def load_appeals(directory: Path = APPEALS_DIR) -> list[Appeal]:
    return load(directory)


def load_hostile(directory: Path = HOSTILE_DIR) -> list[Appeal]:
    return load(directory)
