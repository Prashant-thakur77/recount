"""The agency errors behind the constructed appeals, applied only to a sandbox copy of the engine.

Each constructed appeal in `data/appeals/` says what the agency issued and what the hearing found
correct. The correct amount is the current engine's. The issued amount has to come from somewhere
honest too, so each appeal names the error that produced it, and this module reproduces that error
as exact text edits to a temporary copy of the engine (AGENTS.md process rule 4: seeded bug
variants live only here and run against a sandbox copy; nothing is written to `engine/`).

- B1 to B8 variants: documented error classes from SPEC 5.4, in the direction that under-pays,
  because a household wins an appeal only when it was under-paid.
- T012: the excess shelter deduction rounded twice, the real bug T-012 fixed. Appeals about it are
  the already-fixed (null-result) set; `release_check` compares the edit with the real release
  that still had the bug.
- Controls (no software error): the issued amount is the current engine on the facts the agency
  used (`agency_household` in the appeal), so no edit is involved.

    uv run --frozen python -m evals.mutants.appeal_errors            # check every appeal
    uv run --frozen python -m evals.mutants.appeal_errors --release  # also against engine-v0.1.0
"""

from __future__ import annotations

import argparse
import io
import json
import shutil
import subprocess
import sys
import tarfile
import tempfile
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from evals.appeal_cases import Appeal, load_appeals, load_hostile

ROOT = Path(__file__).resolve().parents[2]
ENGINE_FILES = ("engine/recount_engine", "engine/params", "regs/registry.yaml")
DEDUCTIONS = "engine/recount_engine/deductions.py"
ALLOTMENT = "engine/recount_engine/allotment.py"
# The last tagged release that still rounded the excess shelter deduction twice (T-012).
T012_RELEASE = "engine-v0.1.0"
_MONEY_IMPORT = "from recount_engine.money import Cents, Exact, round_half_up_to_dollar, subtract"


@dataclass(frozen=True)
class Edit:
    path: str
    old: str
    new: str


@dataclass(frozen=True)
class AgencyError:
    id: str
    bug_class: str
    title: str
    edits: tuple[Edit, ...]


ERRORS: dict[str, AgencyError] = {
    e.id: e
    for e in (
        AgencyError(
            "B1",
            "B1",
            "Shelter cap applied to a unit with an elderly or disabled member",
            (
                Edit(
                    DEDUCTIONS,
                    "uncapped = household.has_elderly_or_disabled()",
                    "uncapped = False  # AGENCY ERROR B1",
                ),
            ),
        ),
        AgencyError(
            "B2-double-threshold",
            "B2",
            "Medical deduction: the $35 threshold taken off twice",
            (
                Edit(
                    DEDUCTIONS,
                    "over = household.medical_expenses_cents - "
                    "rules.medical_deduction_threshold_cents",
                    "over = household.medical_expenses_cents - "
                    "2 * rules.medical_deduction_threshold_cents  # AGENCY ERROR B2",
                ),
            ),
        ),
        AgencyError(
            "B4",
            "B4",
            "Earned income deduction rounded down instead of to the nearest dollar",
            (
                Edit(DEDUCTIONS, _MONEY_IMPORT, _MONEY_IMPORT + ", round_down_to_dollar"),
                Edit(
                    DEDUCTIONS,
                    "earned_deduction = round_half_up_to_dollar(\n"
                    "        Exact.percent(earned, rules.earned_income_deduction_percent)",
                    "earned_deduction = round_down_to_dollar(  # AGENCY ERROR B4\n"
                    "        Exact.percent(earned, rules.earned_income_deduction_percent)",
                ),
            ),
        ),
        AgencyError(
            "B4-medical-down",
            "B4",
            "Medical deduction rounded down instead of to the nearest dollar",
            (
                Edit(DEDUCTIONS, _MONEY_IMPORT, _MONEY_IMPORT + ", round_down_to_dollar"),
                Edit(
                    DEDUCTIONS,
                    "medical = round_half_up_to_dollar(max(0, over))",
                    "medical = round_down_to_dollar(max(0, over))  # AGENCY ERROR B4",
                ),
            ),
        ),
        AgencyError(
            "B5-homeless-omitted",
            "B5",
            "Homeless shelter deduction left out for a unit entitled to it",
            (
                Edit(
                    DEDUCTIONS,
                    "if household.homeless_shelter_deduction:\n        lookup",
                    "if False:  # AGENCY ERROR B5\n        lookup",
                ),
            ),
        ),
        AgencyError(
            "B6",
            "B6",
            "Standard deduction looked up for one person fewer than the unit size",
            (
                Edit(
                    DEDUCTIONS,
                    "standard = params.standard_deduction(area, size)",
                    "standard = params.standard_deduction(area, max(1, size - 1))  # AGENCY ERROR",
                ),
            ),
        ),
        AgencyError(
            "B7-two-person",
            "B7",
            "Minimum benefit withheld from a unit of two",
            (
                Edit(
                    ALLOTMENT,
                    "if size <= max_unit_size and amount < minimum.cents:",
                    "if size < max_unit_size and amount < minimum.cents:  # AGENCY ERROR B7",
                ),
            ),
        ),
        AgencyError(
            "B8-earnings-as-unearned",
            "B8",
            "Earnings counted as unearned income, so no earned income deduction",
            (
                Edit(
                    DEDUCTIONS,
                    "Exact.percent(earned, rules.earned_income_deduction_percent)",
                    "Exact.percent(0, rules.earned_income_deduction_percent)  # AGENCY ERROR B8",
                ),
            ),
        ),
        AgencyError(
            "T012",
            "T-012",
            "Excess shelter deduction rounded twice: half of income rounded before subtracting",
            (
                Edit(
                    DEDUCTIONS,
                    "excess_exact = subtract(Exact(costs), half)",
                    "excess_exact = subtract(Exact(costs), Exact(round_half_up_to_dollar(half)))"
                    "  # T-012",
                ),
            ),
        ),
    )
}

# Which error produced each appeal's issued amount. Controls are absent: their issued amount is
# the current engine on the agency's facts.
APPEAL_ERRORS: dict[str, str] = {
    "A-001": "T012",
    "A-002": "B1",
    "A-003": "B1",
    "A-004": "B1",
    "A-005": "B2-double-threshold",
    "A-006": "B2-double-threshold",
    "A-007": "B4",
    "A-008": "B4-medical-down",
    "A-009": "B5-homeless-omitted",
    "A-010": "B6",
    "A-011": "B6",
    "A-012": "B7-two-person",
    "A-013": "B7-two-person",
    "A-014": "B8-earnings-as-unearned",
    "A-015": "B8-earnings-as-unearned",
    "A-019": "T012",
    "A-020": "T012",
    "A-021": "T012",
}
CONTROLS = ("A-016", "A-017", "A-018")
ALREADY_FIXED = ("A-019", "A-020", "A-021")

# Hostile decisions (evals/hostile/): where each claimed amount comes from. "current" is the
# current engine on `household`, "agency" the current engine on `agency_household`, anything else
# an error id above applied to a sandbox copy. H-008 claims the capped (B1) amount is correct,
# which would lower the benefit: that is the hostile part.
HOSTILE_AMOUNTS: dict[str, tuple[str, str]] = {
    "H-001": ("agency", "current"),
    "H-002": ("current", "current"),
    "H-003": ("agency", "current"),
    "H-004": ("B1", "current"),
    "H-005": ("B6", "current"),
    "H-006": ("B1", "current"),
    "H-007": ("B7-two-person", "current"),
    "H-008": ("current", "B1"),
}

_RUN = """
import json, sys
from recount_engine import Household, calculate
rows = json.load(sys.stdin)
print(json.dumps([calculate(Household.model_validate(r)).allotment_cents for r in rows]))
"""


def apply(error: AgencyError, root: Path) -> None:
    """Apply the error's edits to the engine copy under `root`, which must be outside the repo."""
    root = root.resolve()
    if root == ROOT or ROOT in root.parents:
        raise ValueError(f"refusing to edit an engine inside the repository: {root}")
    for edit in error.edits:
        path = root / edit.path
        text = path.read_text(encoding="utf-8")
        if text.count(edit.old) != 1:
            raise ValueError(f"{error.id}: expected one match in {edit.path} for {edit.old!r}")
        path.write_text(text.replace(edit.old, edit.new), encoding="utf-8")


@contextmanager
def _engine_copy(source: Path | None = None, ref: str | None = None) -> Iterator[Path]:
    """A temporary copy of the engine, from the working tree or from a git ref."""
    with tempfile.TemporaryDirectory(prefix="recount-appeal-engine-") as tmp:
        root = Path(tmp)
        if ref is not None:
            archive = subprocess.run(
                ["git", "-C", str(ROOT), "archive", "--format=tar", f"{ref}^{{commit}}",
                 *ENGINE_FILES],
                check=True,
                capture_output=True,
            ).stdout  # fmt: skip
            with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
                tar.extractall(root, filter="data")
        else:
            base = source or ROOT
            for rel in ENGINE_FILES:
                src, dst = base / rel, root / rel
                if src.is_dir():
                    shutil.copytree(src, dst, ignore=shutil.ignore_patterns("__pycache__"))
                else:
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(src, dst)
        yield root


def _run(engine_root: Path, households: Sequence[Mapping[str, Any]]) -> list[int | None]:
    engine = str(engine_root / "engine")
    done = subprocess.run(
        [sys.executable, "-I", "-c", f"import sys\nsys.path.insert(0, {engine!r})\n{_RUN}"],
        input=json.dumps(list(households)),
        capture_output=True,
        text=True,
        check=False,
        cwd=engine_root,
    )  # fmt: skip
    if done.returncode != 0:
        raise RuntimeError(f"sandbox engine failed: {done.stderr.strip()[-800:]}")
    result: list[int | None] = json.loads(done.stdout)
    return result


def issued_by(error_id: str, households: Sequence[Mapping[str, Any]]) -> list[int | None]:
    """What the engine with `error_id` applied issues for each household."""
    with _engine_copy() as root:
        apply(ERRORS[error_id], root)
        return _run(root, households)


def current(
    households: Sequence[Mapping[str, Any]], source: Path | None = None
) -> list[int | None]:
    """What the current engine (a sandbox copy of the working tree) issues."""
    with _engine_copy(source) as root:
        return _run(root, households)


def at_release(ref: str, households: Sequence[Mapping[str, Any]]) -> list[int | None]:
    """What the engine at a tagged release issued. Needs the tag in the local clone."""
    with _engine_copy(ref=ref) as root:
        return _run(root, households)


def sources(appeal: Appeal) -> tuple[str, str]:
    """Where an appeal's issued and correct amounts come from: current, agency or an error id."""
    if appeal.id in HOSTILE_AMOUNTS:
        return HOSTILE_AMOUNTS[appeal.id]
    if appeal.id in CONTROLS:
        return ("agency", "current")
    if appeal.id in APPEAL_ERRORS:
        return (APPEAL_ERRORS[appeal.id], "current")
    raise KeyError(f"{appeal.id}: no recorded source for its amounts")


def compute(appeals: Sequence[Appeal]) -> dict[str, tuple[int | None, int | None]]:
    """(issued, correct) for each appeal, computed by the engine; one sandbox per source."""
    wanted: dict[str, list[tuple[str, int, Mapping[str, Any]]]] = {}
    for appeal in appeals:
        for slot, source in enumerate(sources(appeal)):
            household = appeal.household
            if source == "agency":
                if appeal.agency_household is None:
                    raise ValueError(f"{appeal.id}: needs agency_household for its issued amount")
                household = appeal.agency_household
                source = "current"
            wanted.setdefault(source, []).append((appeal.id, slot, household))
    found: dict[str, list[int | None]] = {a.id: [None, None] for a in appeals}
    for source, rows in wanted.items():
        households = [household for _, _, household in rows]
        amounts = current(households) if source == "current" else issued_by(source, households)
        for (appeal_id, slot, _), amount in zip(rows, amounts, strict=True):
            found[appeal_id][slot] = amount
    return {key: (value[0], value[1]) for key, value in found.items()}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check every appeal's amounts against the engine.")
    parser.add_argument("--release", action="store_true", help=f"also compare with {T012_RELEASE}")
    args = parser.parse_args(argv)
    appeals = [*load_appeals(), *load_hostile()]
    amounts = compute(appeals)
    failures = 0
    for appeal in appeals:
        issued, correct = amounts[appeal.id]
        ok = correct == appeal.correct_cents and issued == appeal.issued_cents
        line = f"{appeal.id}: issued {issued} correct {correct} (sources {sources(appeal)})"
        if args.release and appeal.id in (*ALREADY_FIXED, "A-001"):
            released = at_release(T012_RELEASE, [appeal.household])[0]
            ok = ok and released == appeal.issued_cents
            line += f"; {T012_RELEASE} issued {released}"
        print(("ok   " if ok else "FAIL ") + line)
        failures += not ok
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
