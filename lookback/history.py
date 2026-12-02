"""A seeded 12-month issuance history for the QC FY2024 caseload (SPEC 5.2).

Each regular QC FY2024 unit (the units E1 compares) becomes a household with 12 monthly
determinations, October 2023 to September 2024. Earnings vary month to month from a published
seed; everything else stays as recorded. The same seed always gives the same history, and the
SHA-256 of the canonical history is recorded with every lookback run.
"""

from __future__ import annotations

import csv
import hashlib
import json
import random
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from typing import Any

from evals.e1_qc_fidelity import CSV, to_unit

SAME_AS_RECORDED = Fraction(3, 5)  # share of months whose earnings stay as recorded

MONTHS = [
    f"{y}-{m:02d}"
    for y, m in [(2023, 10), (2023, 11), (2023, 12)] + [(2024, i) for i in range(1, 10)]
]


@dataclass(frozen=True)
class Determination:
    record_id: str
    unit_id: str
    month: str
    issuance_date: str
    household: dict[str, Any]
    options: dict[str, Any]

    @property
    def inputs_hash(self) -> str:
        blob = json.dumps({"household": self.household, "options": self.options}, sort_keys=True)
        return hashlib.sha256(blob.encode()).hexdigest()


def _vary(rng: random.Random, cents: int) -> int:
    """Same as recorded 60% of the time, otherwise up or down by up to 15%, in whole dollars."""
    # An exact 3/5, not the float 0.6: the draws are multiples of 2**-53, and the two cut-offs
    # differ only for the single draw equal to float(0.6), so the published history is unchanged.
    if cents == 0 or Fraction(rng.random()) < SAME_AS_RECORDED:
        return cents
    factor = rng.randint(85, 115)
    return (cents * factor // 100) // 100 * 100


def generate(seed: int, csv_path: Path = CSV, limit: int | None = None) -> list[Determination]:
    rows = list(csv.DictReader(csv_path.open(encoding="utf-8")))
    determinations: list[Determination] = []
    units = 0
    for index, row in enumerate(rows):
        unit = to_unit(row)
        if unit.excluded or unit.household is None:
            continue
        units += 1
        if limit is not None and units > limit:
            break
        unit_id = f"QC24-{row['HHLDNO']}-{index}"
        rng = random.Random(f"{seed}:{unit_id}")
        base = unit.household.model_dump()
        options = unit.options.model_dump()
        for month in MONTHS:
            household = {**base, "earned_income_cents": _vary(rng, base["earned_income_cents"])}
            determinations.append(
                Determination(
                    record_id=f"{unit_id}/{month}",
                    unit_id=unit_id,
                    month=month,
                    issuance_date=f"{month}-01",
                    household=household,
                    options=options,
                )
            )
    return determinations


def history_hash(determinations: list[Determination]) -> str:
    digest = hashlib.sha256()
    for d in determinations:
        digest.update(f"{d.record_id}|{d.issuance_date}|{d.inputs_hash}\n".encode())
    return digest.hexdigest()
