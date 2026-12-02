"""The agent skills: format, discovery link, and references that cannot drift from the code."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any

import pytest
import yaml
from recount_engine import Household, Options, calculate
from recount_engine.rules import ROUNDING_RULES, RULES

from tools.skills import fy_tables

ROOT = Path(__file__).resolve().parents[2]
SKILLS = ROOT / ".claude" / "skills"
REFERENCES = SKILLS / "snap-rules" / "references"
EXPECTED = {"golden-household-check", "qc-fidelity", "lookback-audit", "snap-rules"}
REGISTRY: dict[str, dict[str, Any]] = {
    entry["id"]: entry
    for entry in yaml.safe_load((ROOT / "regs" / "registry.yaml").read_text(encoding="utf-8"))[
        "entries"
    ]
}
REG_ID = re.compile(r"REG-\d+\.\d+(?:-[0-9A-Za-z]+)*")


def squash(text: str) -> str:
    return " ".join(text.split())


def frontmatter(path: Path) -> dict[str, Any]:
    text = path.read_text(encoding="utf-8")
    assert text.startswith("---\n"), f"{path} must open with YAML frontmatter"
    block = text.split("---\n", 2)[1]
    data: dict[str, Any] = yaml.safe_load(block)
    return data


def skill_text() -> dict[Path, str]:
    return {p: p.read_text(encoding="utf-8") for p in sorted(SKILLS.rglob("*.md"))}


def test_the_four_skills_exist() -> None:
    assert {p.name for p in SKILLS.iterdir() if p.is_dir()} == EXPECTED


@pytest.mark.parametrize("name", sorted(EXPECTED))
def test_each_skill_is_in_agent_skills_format(name: str) -> None:
    meta = frontmatter(SKILLS / name / "SKILL.md")
    assert meta["name"] == name
    assert re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", name) and len(name) <= 64
    description = meta["description"]
    assert isinstance(description, str) and 40 <= len(description) <= 1024
    assert re.search(r"\b(?:use|read)\b", description, re.IGNORECASE), "say when to use it"
    assert set(meta) <= {"name", "description", "license", "allowed-tools", "metadata"}


def test_other_agents_find_the_same_skills_through_a_relative_link() -> None:
    link = ROOT / ".agents" / "skills"
    assert link.is_symlink()
    assert os.readlink(link) == "../.claude/skills"
    assert link.resolve() == SKILLS.resolve()


def test_the_fy_tables_are_generated_and_up_to_date() -> None:
    current = (REFERENCES / "fy-tables.md").read_text(encoding="utf-8")
    assert current == fy_tables.render(), "run: uv run --frozen python -m tools.skills.fy_tables"
    assert fy_tables.main(["--check", "--out", str(REFERENCES / "fy-tables.md")]) == 0


def test_a_stale_fy_tables_file_fails_the_check(tmp_path: Path) -> None:
    stale = tmp_path / "fy-tables.md"
    stale.write_text(fy_tables.render().replace("$1,729", "$1,728"), encoding="utf-8")
    assert fy_tables.main(["--check", "--out", str(stale)]) == 1


@pytest.mark.parametrize(
    ("cents", "text"),
    [(0, "$0"), (20566, "$205.66"), (388700, "$3,887"), (5, "$0.05"), (-2500, "-$25")],
)
def test_money_is_formatted_from_integer_cents(cents: int, text: str) -> None:
    assert fy_tables.dollars(cents) == text


def test_every_registry_id_cited_by_a_skill_exists() -> None:
    cited = {match for text in skill_text().values() for match in REG_ID.findall(text)}
    assert len(cited) >= 30
    assert cited <= set(REGISTRY), sorted(cited - set(REGISTRY))


def test_the_formula_names_every_engine_rule_with_its_excerpt() -> None:
    formula = (REFERENCES / "formula.md").read_text(encoding="utf-8")
    for rule in RULES.values():
        if rule.id.startswith("ROUND."):
            continue
        assert f"`{rule.id}`" in formula, rule.id
        assert rule.excerpt_id in formula, (rule.id, rule.excerpt_id)


def test_the_rounding_reference_names_every_rounding_rule() -> None:
    rounding = (REFERENCES / "rounding.md").read_text(encoding="utf-8")
    for rule in ROUNDING_RULES:
        assert f"`{rule.id}`" in rounding and rule.citation in rounding
        assert rule.excerpt_id in rounding


def test_quoted_regulation_text_is_verbatim() -> None:
    rounding = (REFERENCES / "rounding.md").read_text(encoding="utf-8")
    quotes = re.findall(r"^- (REG-[^:]+): \"(.+)\"$", rounding, re.MULTILINE)
    assert len(quotes) == 3
    for excerpt_id, quote in quotes:
        assert squash(quote) in squash(REGISTRY[excerpt_id]["text"]), excerpt_id


BASE: dict[str, Any] = {
    "fiscal_year": 2027,
    "unit_size": 3,
    "assets_cents": 0,
    "categorically_eligible": False,
}
INCONCLUSIVE_CASES: list[tuple[dict[str, Any], dict[str, Any]]] = [
    ({"program": "mfip"}, {}),
    ({"program": "ssi_cap"}, {}),
    ({"utilities": "state_sua"}, {}),
    ({}, {"income_rounding": "state_tanf_procedure"}),
    ({"child_support_paid_cents": 10_000}, {}),
    ({"child_support_paid_cents": 10_000}, {"child_support": "exclusion"}),
    ({"initial_month": True}, {}),
    ({"assets_cents": None}, {}),
    ({"assets_cents": 10**8, "categorically_eligible": None}, {}),
    ({"earned_income_cents": 10**7, "categorically_eligible": None}, {}),
    (
        {
            "unearned_income_cents": 260_000,
            "elderly_or_disabled_members": 1,
            "categorically_eligible": None,
        },
        {},
    ),
]


@pytest.mark.parametrize(("household", "options"), INCONCLUSIVE_CASES)
def test_the_decision_tree_quotes_every_inconclusive_reason(
    household: dict[str, Any], options: dict[str, Any]
) -> None:
    tree = squash((REFERENCES / "decision-tree.md").read_text(encoding="utf-8"))
    result = calculate(Household(**{**BASE, **household}), Options(**options))
    assert result.status.value == "INCONCLUSIVE"
    for reason in result.inconclusive_reasons:
        assert f'"{squash(reason)}"' in tree, reason


def test_the_decision_tree_describes_the_missing_fiscal_year_reason() -> None:
    tree = (REFERENCES / "decision-tree.md").read_text(encoding="utf-8")
    result = calculate(Household(**{**BASE, "fiscal_year": 2031}))
    (reason,) = result.inconclusive_reasons
    assert reason.replace("2031", "<YEAR>") in tree


def test_the_golden_skill_lists_its_steps_and_its_script() -> None:
    text = (SKILLS / "golden-household-check" / "SKILL.md").read_text(encoding="utf-8")
    for needle in (
        "make verify",
        "uv run --frozen pytest engine/tests/test_engine_golden.py",
        "cd reference && npx vitest run test/golden.test.ts",
        "make compare",
        "evidence/runs/<ticket>/golden.json",
        "python -m tools.skills.golden_check",
        "Stop and ask",
        "0 disagreements",
    ):
        assert needle in text, needle


def test_the_qc_skill_compares_with_the_baseline() -> None:
    text = (SKILLS / "qc-fidelity" / "SKILL.md").read_text(encoding="utf-8")
    for needle in (
        "make qc-download",
        "uv run --frozen python -m evals.e1_qc_fidelity",
        "evals/baseline.json",
        "no drop from the baseline",
    ):
        assert needle in text, needle


def test_the_lookback_skill_says_what_is_not_implemented() -> None:
    text = (SKILLS / "lookback-audit" / "SKILL.md").read_text(encoding="utf-8")
    assert "not implemented" in text and "INCOMPLETE" in text
    assert not (ROOT / "lookback").exists() or "planned" in text


def test_a_new_fiscal_year_file_gets_its_own_tables(tmp_path: Path) -> None:
    params = ROOT / "engine" / "params"
    for name in ("fy2027.json", "fy2024.json", "regulatory.json"):
        (tmp_path / name).write_text((params / name).read_text(encoding="utf-8"), "utf-8")
    data = json.loads((params / "fy2027.json").read_text(encoding="utf-8"))
    data["fiscal_year"] = 2028
    (tmp_path / "fy2028.json").write_text(json.dumps(data), "utf-8")
    text = fy_tables.render(tmp_path)
    assert text.index("## FY2028") < text.index("## FY2027") < text.index("## FY2024")


def test_the_optional_size_6_note_may_be_absent(tmp_path: Path) -> None:
    params = ROOT / "engine" / "params"
    for name in ("fy2027.json", "fy2024.json", "regulatory.json"):
        (tmp_path / name).write_text((params / name).read_text(encoding="utf-8"), "utf-8")
    data = json.loads((params / "fy2024.json").read_text(encoding="utf-8"))
    del data["standard_deduction"]["applies_from_size_6"]
    (tmp_path / "fy2024.json").write_text(json.dumps(data), "utf-8")
    assert "The last size listed applies to every larger unit" in fy_tables.render(tmp_path)


def test_a_year_file_whose_contents_name_another_year_is_refused(tmp_path: Path) -> None:
    params = ROOT / "engine" / "params"
    for name in ("fy2027.json", "fy2024.json", "regulatory.json"):
        (tmp_path / name).write_text((params / name).read_text(encoding="utf-8"), "utf-8")
    # a new year copied from the last one, its fiscal_year left unchanged
    (tmp_path / "fy2028.json").write_text((params / "fy2027.json").read_text("utf-8"), "utf-8")
    with pytest.raises(ValueError, match=r"fy2028\.json"):
        fy_tables.render(tmp_path)
