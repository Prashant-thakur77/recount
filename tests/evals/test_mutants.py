"""E3 mutants live only in a sandbox: never in engine/, never inside the repository."""

from __future__ import annotations

import hashlib
import shutil
from pathlib import Path
from typing import Any

import pytest

from evals import answer_key
from evals.mutants import (
    MUTANTS,
    ROOT,
    TABLES,
    Edit,
    Mutant,
    MutantBlocked,
    apply,
    base_commit,
    sandbox,
)

ENGINE = ROOT / "engine"


def _tree_hash(folder: Path) -> str:
    digest = hashlib.sha256()
    files = (p for p in folder.rglob("*") if p.is_file() and "__pycache__" not in p.parts)
    for path in sorted(files):
        digest.update(str(path.relative_to(folder)).encode() + b"\0" + path.read_bytes())
    return digest.hexdigest()


def _tags_available() -> bool:
    try:
        base_commit()
    except Exception:
        return False
    return True


needs_tags = pytest.mark.skipif(not _tags_available(), reason="needs the git history and tags")


def test_every_bug_class_has_a_mutant() -> None:
    assert sorted(MUTANTS) == [f"B{i}" for i in range(1, 9)]
    assert all(m.expected in {"under-pays", "over-pays", "mixed"} for m in MUTANTS.values())


def test_no_mutant_edit_is_in_the_engine() -> None:
    sources = "\n".join(p.read_text("utf-8") for p in (ENGINE / "recount_engine").rglob("*.py"))
    assert "MUTANT" not in sources
    for mutant in MUTANTS.values():
        for edit in mutant.edits:
            assert edit.new not in sources, f"{mutant.id} edit found in engine/"


def test_apply_refuses_any_path_inside_the_repository() -> None:
    for inside in (ROOT, ENGINE, ROOT / "data" / "lookback" / "not-there"):
        with pytest.raises(ValueError, match="inside the repository"):
            apply(MUTANTS["B1"], inside)


def test_an_edit_that_does_not_match_exactly_once_fails(tmp_path: Path) -> None:
    target = tmp_path / "engine" / "x.py"
    target.parent.mkdir(parents=True)
    target.write_text("a = 1\na = 1\n", encoding="utf-8")
    twice = Mutant("BX", "test", "mixed", (Edit("engine/x.py", "a = 1", "a = 2"),))
    with pytest.raises(ValueError, match="expected one match"):
        apply(twice, tmp_path)
    never = Mutant("BX", "test", "mixed", (Edit("engine/x.py", "b = 1", "b = 2"),))
    with pytest.raises(ValueError, match="expected one match"):
        apply(never, tmp_path)


@needs_tags
@pytest.mark.skipif((TABLES / "fy2023.json").exists(), reason="the FY2023 table is present")
def test_b3_is_blocked_without_a_cited_table() -> None:
    with pytest.raises(MutantBlocked, match=r"fy2023\.json"), sandbox("B3"):
        pass


@needs_tags
def test_sandboxes_are_temporary_outside_the_repo_and_leave_engine_untouched() -> None:
    before = _tree_hash(ENGINE)
    for mutant_id, mutant in MUTANTS.items():
        try:
            with sandbox(mutant_id) as root:
                assert ROOT not in root.resolve().parents
                kept = root
                for edit in mutant.edits:
                    assert edit.new in (root / edit.path).read_text("utf-8")
        except MutantBlocked:
            continue
        assert not kept.exists()
    assert _tree_hash(ENGINE) == before


HOUSEHOLD: dict[str, Any] = {
    "fiscal_year": 2024, "unit_size": 1, "assets_cents": 0, "categorically_eligible": True,
}  # fmt: skip

# One household per mutant that the bug changes, and the direction it moves the benefit.
CASES: dict[str, tuple[dict[str, Any], str]] = {
    "B1": ({"elderly_or_disabled_members": 1, "unearned_income_cents": 100000,
            "shelter_costs_cents": 200000}, "under"),
    "B2": ({"elderly_or_disabled_members": 1, "unearned_income_cents": 100000,
            "medical_expenses_cents": 10000}, "over"),
    "B4": ({"earned_income_cents": 101800}, "under"),
    "B5": ({"homeless_shelter_deduction": True, "unearned_income_cents": 100000,
            "shelter_costs_cents": 50000}, "over"),
    "B6": ({"unit_size": 4, "unearned_income_cents": 150000}, "under"),
    "B7": ({"unit_size": 3, "unearned_income_cents": 300000}, "over"),
    "B8": ({"unearned_income_cents": 100000}, "over"),
}  # fmt: skip


@needs_tags
@pytest.mark.parametrize("mutant_id", sorted(CASES))
def test_each_mutant_moves_a_benefit_the_way_its_class_says(mutant_id: str) -> None:
    changes, direction = CASES[mutant_id]
    rows = [{"id": "h", "household": {**HOUSEHOLD, **changes}, "options": {}}]
    with sandbox(mutant_id) as root:
        status, issued = answer_key.issue(root, rows)["h"]
    correct = answer_key.python_truth(rows)["h"]
    assert status == "ELIGIBLE" and correct[0] == "ELIGIBLE"
    assert issued is not None and correct[1] is not None
    assert (issued < correct[1]) if direction == "under" else (issued > correct[1])


@needs_tags
def test_the_unmutated_base_release_issues_what_the_working_engine_does(tmp_path: Path) -> None:
    rows = [
        {"id": m, "household": {**HOUSEHOLD, **changes}, "options": {}}
        for m, (changes, _) in CASES.items()
    ]
    with sandbox("B1") as root:
        base = tmp_path / "base"
        shutil.copytree(root, base)
    deductions = base / "engine" / "recount_engine" / "deductions.py"
    text = deductions.read_text("utf-8")
    deductions.write_text(text.replace(MUTANTS["B1"].edits[0].new, MUTANTS["B1"].edits[0].old))
    assert answer_key.issue(base, rows) == answer_key.python_truth(rows)
