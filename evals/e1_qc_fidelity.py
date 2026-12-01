"""E1: does the engine reproduce USDA's calculated benefits on the QC FY2024 microdata?

    python -m evals.e1_qc_fidelity [--csv data/qc/raw/qc_pub_fy2024.csv] [--out <json>]

Each QC unit is mapped to an engine household with data/qc/codebook_map.yaml, run through the
FY2024 engine, and compared with USDA's constructed benefit FSBEN. Every mismatch is assigned a
cause: the first calculation step where the engine and USDA's constructed values differ.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from recount_engine import Household, Options, Result, Status, calculate
from recount_engine.params import load

ROOT = Path(__file__).resolve().parents[1]
CSV = ROOT / "data" / "qc" / "raw" / "qc_pub_fy2024.csv"
OUT = ROOT / "evals" / "results" / "e1.json"
FISCAL_YEAR = 2024
ALASKA_TIERS = ("alaska_urban", "alaska_rural_1", "alaska_rural_2")
STATE_AREA = {"15": "hawaii", "66": "guam", "78": "virgin_islands"}

# States with a standard medical deduction demonstration in FY2024 (tech doc Table F.4 and
# Table III.4), by FIPS code. The engine does not model these State waivers.
SMD_STATES = {
    "1", "4", "5", "6", "8", "13", "16", "17", "19", "20", "21", "22", "25", "26", "29", "33",
    "38", "41", "44", "45", "46", "48", "50", "51", "56",
}  # fmt: skip
ILLINOIS = "17"

EARNED_ROUNDING = (
    "earned income deduction rounding (USDA rounds down; 7 CFR 273.10(e)(1)(ii)(A) rounds half up)"
)
ILLINOIS_STANDARD = (
    "Illinois lowers its standard deduction for its medical demonstration (Table III.4)"
)
SMD = "State standard medical deduction demonstration (Table F.4), not modelled"


def dollars(row: dict[str, str], name: str) -> int:
    """A QC whole-dollar field as integer cents; blank or '.' (missing) counts as 0."""
    value = row.get(name, "").strip()
    if value in ("", "."):
        return 0
    return int(round_whole(value)) * 100


def round_whole(text: str) -> int:
    whole, _, frac = text.partition(".")
    if frac.strip("0"):
        raise ValueError(f"expected whole dollars, got {text!r}")
    return int(whole)


def integer(row: dict[str, str], name: str) -> int:
    value = row.get(name, "").strip()
    return 0 if value in ("", ".") else round_whole(value)


def area_for(row: dict[str, str]) -> str | None:
    """Area by State FIPS. Alaska's tier is matched from the unit's own maximum benefit."""
    state = row["STATE"].strip()
    if state != "2":
        return STATE_AREA.get(state, "contiguous")
    params = load(FISCAL_YEAR)
    size, benmax = integer(row, "FSUSIZE"), dollars(row, "BENMAX")
    tiers = [t for t in ALASKA_TIERS if params.max_allotment(t, size).cents == benmax]  # type: ignore[arg-type]
    return tiers[0] if len(tiers) == 1 else None


@dataclass
class Unit:
    row: dict[str, str]
    excluded: str | None = None
    household: Household | None = None
    options: Options = field(default_factory=Options)


def to_unit(row: dict[str, str]) -> Unit:
    if row.get("MN_FIP", "").strip() == "1":
        return Unit(row, excluded="MFIP (Minnesota's own formula)")
    if row.get("SSI_CAP", "").strip() in ("2", "3"):
        return Unit(row, excluded="SSI-CAP standard benefit")
    area = area_for(row)
    if area is None:
        return Unit(row, excluded="Alaska tier could not be matched from BENMAX")
    size = integer(row, "FSUSIZE")
    medical_over_35 = dollars(row, "FSMEDEXP")
    excluded_child_support = dollars(row, "EXCL_FSCSDED")
    household = Household(
        fiscal_year=FISCAL_YEAR,
        area=area,  # type: ignore[arg-type]
        unit_size=size,
        elderly_or_disabled_members=min(size, integer(row, "FSNELDER") + integer(row, "FSNDIS")),
        earned_income_cents=dollars(row, "FSEARN"),
        unearned_income_cents=dollars(row, "FSUNEARN"),
        dependent_care_cents=dollars(row, "FSDEPDED"),
        # A State that excludes child support from income records it in EXCL_FSCSDED, not
        # FSCSDED; the engine returns INCONCLUSIVE for the exclusion option.
        child_support_paid_cents=excluded_child_support or dollars(row, "FSCSDED"),
        medical_expenses_cents=medical_over_35 + 3500 if medical_over_35 else 0,
        shelter_costs_cents=dollars(row, "FSSLTEXP"),
        homeless_shelter_deduction=row.get("HOMEDED", "").strip() == "3",
        assets_cents=dollars(row, "FSASSET"),
        categorically_eligible=integer(row, "CAT_ELIG") > 0,
    )
    options = Options(child_support="exclusion" if excluded_child_support else "deduction")
    return Unit(row, household=household, options=options)


def line(result: Result, line_id: str) -> int | None:
    return next((x.amount_cents for x in result.lines if x.id == line_id), None)


# Calculation steps in order: (cause name, engine line, QC variable, sign of the engine line).
STEPS = (
    ("gross income", "SNAP.GROSS_INCOME", "FSGRINC", 1),
    ("earned income deduction", "SNAP.EARNED_DED", "FSERNDED", -1),
    ("standard deduction", "SNAP.STD_DED", "FSSTDDED", -1),
    ("medical deduction", "SNAP.MEDICAL_DED", "FSMEDDED", -1),
    ("homeless shelter deduction", "SNAP.HOMELESS_DED", "HOMELESS_DED", -1),
    ("excess shelter deduction", "SNAP.SHELTER_DED", "FSSLTDED", -1),
    ("net income", "SNAP.NET_INCOME", "FSNETINC", 1),
    ("maximum allotment", "SNAP.MAX_ALLOTMENT", "BENMAX", 1),
)


# Table F.4: each standard medical deduction State's standard amount, in dollars, by FIPS.
SMD_STANDARD = {
    "1": 140, "4": 145, "5": 103, "6": 120, "8": 165, "13": 161, "16": 144, "17": 150,
    "19": 140, "20": 140, "21": 137, "22": 161, "25": 155, "26": 165, "29": 135, "33": 135,
    "38": 140, "41": 170, "44": 183, "45": 175, "46": 165, "48": 135, "50": 156, "51": 200,
    "56": 140,
}  # fmt: skip
SHELTER_DOUBLE_ROUNDING = (
    "excess shelter deduction: engine rounds half of income before subtracting; USDA rounds once"
)


def _half_up(numerator: int, denominator: int) -> int:
    """Whole dollars, in cents, of numerator/denominator cents (50 cents and up round up)."""
    return ((numerator + 50 * denominator) // (100 * denominator)) * 100


def cause(unit: Unit, result: Result) -> str:
    """The first step where the engine's value differs from USDA's constructed value, named
    only after its mechanism is confirmed; anything else is reported as unexplained."""
    if result.status == Status.INELIGIBLE:
        return "eligibility test: " + "; ".join(result.ineligible_reasons)
    row = unit.row
    state = row["STATE"].strip()
    for name, line_id, variable, sign in STEPS:
        mine = line(result, line_id)
        mine = 0 if mine is None else sign * mine
        theirs = dollars(row, variable)
        if mine == theirs:
            continue
        earned = dollars(row, "FSEARN")
        if name == "earned income deduction" and (
            theirs == (earned * 20 // 100) // 100 * 100 and mine == _half_up(earned * 20, 100)
        ):
            return EARNED_ROUNDING
        if name == "homeless shelter deduction" and theirs == 18000 and mine == 17966:
            return "homeless deduction recorded as $180 in QC (Table F.3 note a)"
        if name == "standard deduction" and state == ILLINOIS and theirs == mine - 700:
            return ILLINOIS_STANDARD
        if name == "medical deduction" and theirs == SMD_STANDARD.get(state, -1) * 100:
            return SMD
        if name == "excess shelter deduction":
            adjusted = line(result, "SNAP.ADJUSTED_INCOME") or 0
            costs = dollars(row, "FSSLTEXP")
            once = _half_up(max(0, 2 * costs - adjusted), 2)  # costs - adjusted/2, rounded once
            if theirs == once and mine == max(0, costs - _half_up(adjusted, 2)):
                return SHELTER_DOUBLE_ROUNDING
        return f"unexplained: {name}"
    return "unexplained: benefit step (30% of net income, minimum benefit or floor)"


def rate(part: float, whole: float) -> float:
    return round(part / whole, 6) if whole else 0.0


def evaluate(csv_path: Path = CSV) -> dict[str, Any]:
    rows = list(csv.DictReader(csv_path.open(encoding="utf-8")))
    excluded: Counter[str] = Counter()
    inconclusive: Counter[str] = Counter()
    causes: Counter[str] = Counter()
    weighted_causes: dict[str, float] = {}
    compared = exact = within5 = 0
    w_compared = w_exact = w_within5 = 0.0
    examples: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        unit = to_unit(row)
        if unit.excluded:
            excluded[unit.excluded] += 1
            continue
        assert unit.household is not None
        result = calculate(unit.household, unit.options)
        if result.status == Status.INCONCLUSIVE:
            for reason in result.inconclusive_reasons:
                inconclusive[reason.split(":")[0].split(" (")[0]] += 1
            continue
        weight = float(row["FYWGT"])
        compared += 1
        w_compared += weight
        engine_cents = result.allotment_cents or 0
        usda_cents = dollars(row, "FSBEN")
        difference = abs(engine_cents - usda_cents)
        if difference == 0:
            exact += 1
            w_exact += weight
        if difference <= 500:
            within5 += 1
            w_within5 += weight
        if difference:
            why = cause(unit, result)
            causes[why] += 1
            weighted_causes[why] = weighted_causes.get(why, 0.0) + weight
            bucket = examples.setdefault(why, [])
            if len(bucket) < 3:
                bucket.append(
                    {
                        "HHLDNO": row["HHLDNO"],
                        "engine_cents": engine_cents,
                        "fsben_cents": usda_cents,
                        "household": unit.household.model_dump(),
                    }
                )
    total = len(rows)
    inconclusive_units = total - sum(excluded.values()) - compared
    return {
        "eval": "E1",
        "question": "Does the engine reproduce USDA's calculated benefits (FSBEN) on QC FY2024?",
        "data": {
            "file": "qc_pub_fy2024.csv",
            "sha256": hashlib.sha256(csv_path.read_bytes()).hexdigest(),
            "units": total,
        },
        "excluded": dict(excluded.most_common()),
        "inconclusive": {
            "units": inconclusive_units,
            "share_of_eligible_population": rate(
                inconclusive_units, total - sum(excluded.values())
            ),
            "reasons": dict(inconclusive.most_common()),
        },
        "compared": compared,
        "unweighted": {
            "exact_match_rate": rate(exact, compared),
            "within_5_dollars_rate": rate(within5, compared),
            "exact_matches": exact,
            "mismatches": compared - exact,
        },
        "weighted_by_FYWGT": {
            "exact_match_rate": rate(w_exact, w_compared),
            "within_5_dollars_rate": rate(w_within5, w_compared),
        },
        "mismatch_causes": {
            why: {
                "units": n,
                "share_of_compared": rate(n, compared),
                "weighted_share": rate(weighted_causes[why], w_compared),
            }
            for why, n in causes.most_common()
        },
        "examples": examples,
        "targets": {"exact_match_rate": 0.95, "within_5_dollars_rate": 0.98},
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--csv", type=Path, default=CSV)
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args(argv)
    if not args.csv.exists():
        print(f"{args.csv} not found: run make qc-download", file=sys.stderr)
        return 2
    report = evaluate(args.csv)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    summary = {k: report[k] for k in ("compared", "unweighted", "weighted_by_FYWGT")}
    summary["inconclusive_units"] = report["inconclusive"]["units"]
    summary["top_causes"] = dict(list(report["mismatch_causes"].items())[:8])
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
