"""Seeded bug classes B1-B8 for E3, applied only to a sandbox copy of the engine (SPEC 5.4).

Each mutant is a list of exact text edits to the engine as it was at a tagged release. `sandbox()`
extracts that release with `git archive` into a new temporary directory outside the repository,
applies the edits there, and deletes the directory afterwards. Nothing here writes to `engine/`,
and the edits are never committed as engine code (AGENTS.md process rule 4): a mutant exists only
as the text below and, for the length of one run, in a temporary directory.

An edit must match its file exactly once; if the release's code has moved on, the mutant fails
loudly instead of silently doing nothing.
"""

from __future__ import annotations

import io
import shutil
import subprocess
import tarfile
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BASE_RELEASE = "engine-v0.2.0"
EXTRACT = ("engine/recount_engine", "engine/params", "regs/registry.yaml")
TABLES = Path(__file__).resolve().parent / "tables"

DEDUCTIONS = "engine/recount_engine/deductions.py"
ALLOTMENT = "engine/recount_engine/allotment.py"
PARAMS = "engine/recount_engine/params.py"


class MutantBlocked(RuntimeError):
    """A mutant cannot be built honestly (for example a cited table it needs is missing)."""


@dataclass(frozen=True)
class Edit:
    path: str
    old: str
    new: str


@dataclass(frozen=True)
class Mutant:
    id: str
    title: str
    expected: str  # "under-pays", "over-pays" or "mixed": what the bug class does to benefits
    edits: tuple[Edit, ...]
    tables: tuple[str, ...] = ()  # files from evals/mutants/tables/ copied into engine/params


MUTANTS: dict[str, Mutant] = {
    m.id: m
    for m in (
        Mutant(
            "B1",
            "Shelter cap applied to a unit with an elderly or disabled member",
            "under-pays",
            (
                Edit(
                    DEDUCTIONS,
                    "uncapped = household.has_elderly_or_disabled()",
                    "uncapped = False  # MUTANT B1",
                ),
            ),
        ),
        Mutant(
            "B2",
            "Medical deduction without the $35 threshold",
            "over-pays",
            (
                Edit(
                    DEDUCTIONS,
                    "over = household.medical_expenses_cents - "
                    "rules.medical_deduction_threshold_cents",
                    "over = household.medical_expenses_cents  # MUTANT B2",
                ),
            ),
        ),
        Mutant(
            "B3",
            "Fiscal-year rollover: last year's table used after 1 October",
            "under-pays",
            (
                Edit(
                    PARAMS,
                    'path = params_dir / f"fy{fiscal_year}.json"',
                    'path = params_dir / f"fy{fiscal_year - 1}.json"  # MUTANT B3',
                ),
                Edit(
                    PARAMS,
                    'if data.get("fiscal_year") != fiscal_year:',
                    'if data.get("fiscal_year") != fiscal_year - 1:  # MUTANT B3',
                ),
            ),
            tables=("fy2023.json",),
        ),
        Mutant(
            "B4",
            "Earned income deduction rounded down instead of to the nearest dollar",
            "under-pays",
            (
                Edit(
                    DEDUCTIONS,
                    "from recount_engine.money import Cents, Exact, round_half_up_to_dollar, "
                    "subtract",
                    "from recount_engine.money import Cents, Exact, round_half_up_to_dollar, "
                    "subtract, round_down_to_dollar",
                ),
                Edit(
                    DEDUCTIONS,
                    "earned_deduction = round_half_up_to_dollar(\n"
                    "        Exact.percent(earned, rules.earned_income_deduction_percent)",
                    "earned_deduction = round_down_to_dollar(  # MUTANT B4\n"
                    "        Exact.percent(earned, rules.earned_income_deduction_percent)",
                ),
            ),
        ),
        Mutant(
            "B5",
            "Excess shelter deduction also given to a unit taking the homeless deduction",
            "over-pays",
            (
                Edit(
                    DEDUCTIONS,
                    "if not household.homeless_shelter_deduction:",
                    "if True:  # MUTANT B5",
                ),
            ),
        ),
        Mutant(
            "B6",
            "Standard deduction looked up for one person fewer than the unit size",
            "under-pays",
            (
                Edit(
                    DEDUCTIONS,
                    "standard = params.standard_deduction(area, size)",
                    "standard = params.standard_deduction(area, max(1, size - 1))  # MUTANT B6",
                ),
            ),
        ),
        Mutant(
            "B7",
            "Minimum benefit applied to units of 3 or more",
            "over-pays",
            (
                Edit(
                    ALLOTMENT,
                    "if size <= max_unit_size and amount < minimum.cents:",
                    "if amount < minimum.cents:  # MUTANT B7",
                ),
            ),
        ),
        Mutant(
            "B8",
            "Earned income deduction taken on unearned income too",
            "over-pays",
            (
                Edit(
                    DEDUCTIONS,
                    "Exact.percent(earned, rules.earned_income_deduction_percent)",
                    "Exact.percent(gross, rules.earned_income_deduction_percent)  # MUTANT B8",
                ),
            ),
        ),
    )
}


def apply(mutant: Mutant, root: Path) -> None:
    """Apply the mutant's edits to the engine tree under `root`, which must be outside the repo."""
    root = root.resolve()
    if root == ROOT or ROOT in root.parents:
        raise ValueError(f"refusing to mutate a path inside the repository: {root}")
    for name in mutant.tables:
        table = TABLES / name
        if not table.is_file():
            raise MutantBlocked(
                f"{mutant.id} needs evals/mutants/tables/{name}, a parameter table with a "
                "cited source; it is not in the repository"
            )
        shutil.copyfile(table, root / "engine" / "params" / name)
    for edit in mutant.edits:
        path = root / edit.path
        text = path.read_text(encoding="utf-8")
        if text.count(edit.old) != 1:
            raise ValueError(f"{mutant.id}: expected one match in {edit.path} for {edit.old!r}")
        path.write_text(text.replace(edit.old, edit.new), encoding="utf-8")


def _archive(ref: str) -> bytes:
    return subprocess.run(
        ["git", "-C", str(ROOT), "archive", "--format=tar", f"{ref}^{{commit}}", *EXTRACT],
        check=True,
        capture_output=True,
    ).stdout


def base_commit(ref: str = BASE_RELEASE) -> str:
    return subprocess.run(
        ["git", "-C", str(ROOT), "rev-parse", f"{ref}^{{commit}}"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


@contextmanager
def release(ref: str = BASE_RELEASE, prefix: str = "recount-release-") -> Iterator[Path]:
    """A temporary, unmodified copy of the engine at `ref`; removed on exit.

    The yielded directory holds `engine/recount_engine`, `engine/params` and
    `regs/registry.yaml`, the same layout `lookback.engine_at` extracts for a release.
    """
    with tempfile.TemporaryDirectory(prefix=prefix) as tmp:
        root = Path(tmp)
        with tarfile.open(fileobj=io.BytesIO(_archive(ref))) as tar:
            tar.extractall(root, filter="data")
        yield root


@contextmanager
def sandbox(mutant_id: str, ref: str = BASE_RELEASE) -> Iterator[Path]:
    """A temporary copy of the engine at `ref` with one mutant applied; removed on exit."""
    mutant = MUTANTS[mutant_id]
    with release(ref, prefix=f"recount-mutant-{mutant_id}-") as root:
        apply(mutant, root)
        yield root
