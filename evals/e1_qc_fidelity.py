"""E1: does the engine reproduce USDA's calculated benefits on the QC FY2024 microdata?

    python -m evals.e1_qc_fidelity [--csv data/qc/raw/qc_pub_fy2024.csv] [--out <json>]
                                   [--baseline evals/baseline.json]

Each QC unit is mapped to an engine household with data/qc/codebook_map.yaml (every column is
looked up there by its role), run through the FY2024 engine, and compared with USDA's constructed
benefit FSBEN. Every mismatch is assigned a cause: the first calculation step where the engine
and USDA's constructed values differ. With --baseline, the run fails if the exact-match or
within-$5 rate falls below the recorded baseline, if fewer units are compared, or if the data
file is not the baseline's.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml
from recount_engine import Household, Options, Result, Status, calculate
from recount_engine.params import load

ROOT = Path(__file__).resolve().parents[1]
CSV = ROOT / "data" / "qc" / "raw" / "qc_pub_fy2024.csv"
OUT = ROOT / "evals" / "results" / "e1.json"
CODEBOOK_MAP = ROOT / "data" / "qc" / "codebook_map.yaml"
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


# Calculation steps in order: (cause name, engine line, sign of the engine line). The QC value
# each line is compared with is the column whose role in the codebook map is the line ID.
STEPS = (
    ("gross income", "SNAP.GROSS_INCOME", 1),
    ("earned income deduction", "SNAP.EARNED_DED", -1),
    ("standard deduction", "SNAP.STD_DED", -1),
    ("medical deduction", "SNAP.MEDICAL_DED", -1),
    ("homeless shelter deduction", "SNAP.HOMELESS_DED", -1),
    ("excess shelter deduction", "SNAP.SHELTER_DED", -1),
    ("net income", "SNAP.NET_INCOME", 1),
    ("maximum allotment", "SNAP.MAX_ALLOTMENT", 1),
)

# Every column E1 reads, by the role the codebook map gives it.
ROLES = (
    "record_id", "state", "weight", "unit_size", "elderly_members", "disabled_members",
    "earned_income", "unearned_income", "dependent_care", "child_support_deduction",
    "child_support_excluded", "medical_expenses_over_35", "shelter_costs", "homeless_indicator",
    "assets", "categorical_eligibility", "mfip", "ssi_cap", "benefit", "max_benefit",
    *(line_id for _, line_id, _ in STEPS),
)  # fmt: skip


def columns(map_path: Path = CODEBOOK_MAP) -> dict[str, str]:
    """Role -> QC column name, read from the codebook map. Each role must be named exactly once."""
    variables = yaml.safe_load(map_path.read_text(encoding="utf-8"))["variables"]
    found: dict[str, list[str]] = {}
    for name, entry in variables.items():
        for role in entry.get("roles", []):
            found.setdefault(role, []).append(name)
    missing = [role for role in ROLES if role not in found]
    if missing:
        raise ValueError(f"{map_path.name} names no column for: {', '.join(missing)}")
    repeated = {role: names for role, names in found.items() if len(names) > 1}
    if repeated:
        raise ValueError(f"{map_path.name} names more than one column for: {repeated}")
    unknown = sorted(set(found) - set(ROLES))
    if unknown:
        raise ValueError(f"{map_path.name} has roles E1 does not use: {', '.join(unknown)}")
    return {role: found[role][0] for role in ROLES}


COLUMNS = columns()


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


def known(row: dict[str, str], name: str) -> int | None:
    """A QC whole-number field, or None when it is blank or '.' (missing, not zero)."""
    value = row.get(name, "").strip()
    return None if value in ("", ".") else round_whole(value)


def area_for(row: dict[str, str], c: Mapping[str, str] = COLUMNS) -> str | None:
    """Area by State FIPS. Alaska's tier is matched from the unit's own maximum benefit."""
    state = row[c["state"]].strip()
    if state != "2":
        return STATE_AREA.get(state, "contiguous")
    params = load(FISCAL_YEAR)
    size, benmax = integer(row, c["unit_size"]), dollars(row, c["max_benefit"])
    tiers = [t for t in ALASKA_TIERS if params.max_allotment(t, size).cents == benmax]  # type: ignore[arg-type]
    return tiers[0] if len(tiers) == 1 else None


@dataclass
class Unit:
    row: dict[str, str]
    excluded: str | None = None
    # Set when the row itself cannot settle a fact the engine needs. The unit stays in the
    # population and is reported as INCONCLUSIVE with this reason, like the engine's own.
    inconclusive: str | None = None
    household: Household | None = None
    options: Options = field(default_factory=Options)


def to_unit(row: dict[str, str], columns: Mapping[str, str] = COLUMNS) -> Unit:
    c = columns
    if row.get(c["mfip"], "").strip() == "1":
        return Unit(row, excluded="MFIP (Minnesota's own formula)")
    if row.get(c["ssi_cap"], "").strip() in ("2", "3"):
        return Unit(row, excluded="SSI-CAP standard benefit")
    area = area_for(row, c)
    if area is None:
        return Unit(row, inconclusive="Alaska allotment area could not be matched from BENMAX")
    size = integer(row, c["unit_size"])
    medical_over_35 = dollars(row, c["medical_expenses_over_35"])
    excluded_child_support = dollars(row, c["child_support_excluded"])
    members = integer(row, c["elderly_members"]) + integer(row, c["disabled_members"])
    assets = known(row, c["assets"])
    categorical = known(row, c["categorical_eligibility"])
    household = Household(
        fiscal_year=FISCAL_YEAR,
        area=area,  # type: ignore[arg-type]
        unit_size=size,
        elderly_or_disabled_members=min(size, members),
        earned_income_cents=dollars(row, c["earned_income"]),
        unearned_income_cents=dollars(row, c["unearned_income"]),
        dependent_care_cents=dollars(row, c["dependent_care"]),
        # A State that excludes child support from income records it in EXCL_FSCSDED, not
        # FSCSDED; the engine returns INCONCLUSIVE for the exclusion option.
        child_support_paid_cents=excluded_child_support
        or dollars(row, c["child_support_deduction"]),
        medical_expenses_cents=medical_over_35 + 3500 if medical_over_35 else 0,
        shelter_costs_cents=dollars(row, c["shelter_costs"]),
        homeless_shelter_deduction=row.get(c["homeless_indicator"], "").strip() == "3",
        # Missing assets or eligibility stay unknown, so the engine can say INCONCLUSIVE.
        assets_cents=None if assets is None else assets * 100,
        categorically_eligible=None if categorical is None else categorical > 0,
    )
    options = Options(child_support="exclusion" if excluded_child_support else "deduction")
    return Unit(row, household=household, options=options)


def line(result: Result, line_id: str) -> int | None:
    return next((x.amount_cents for x in result.lines if x.id == line_id), None)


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


def cause(unit: Unit, result: Result, columns: Mapping[str, str] = COLUMNS) -> str:
    """The first step where the engine's value differs from USDA's constructed value, named
    only after its mechanism is confirmed; anything else is reported as unexplained."""
    if result.status == Status.INELIGIBLE:
        return "eligibility test: " + "; ".join(result.ineligible_reasons)
    row, c = unit.row, columns
    state = row[c["state"]].strip()
    for name, line_id, sign in STEPS:
        mine = line(result, line_id)
        mine = 0 if mine is None else sign * mine
        theirs = dollars(row, c[line_id])
        if mine == theirs:
            continue
        earned = dollars(row, c["earned_income"])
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
            costs = dollars(row, c["shelter_costs"])
            once = _half_up(max(0, 2 * costs - adjusted), 2)  # costs - adjusted/2, rounded once
            if theirs == once and mine == max(0, costs - _half_up(adjusted, 2)):
                return SHELTER_DOUBLE_ROUNDING
        return f"unexplained: {name}"
    return "unexplained: benefit step (30% of net income, minimum benefit or floor)"


def rate(part: float, whole: float) -> float:
    return round(part / whole, 6) if whole else 0.0


def evaluate(csv_path: Path = CSV, columns: Mapping[str, str] = COLUMNS) -> dict[str, Any]:
    c = columns
    with csv_path.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    excluded: Counter[str] = Counter()
    inconclusive: Counter[str] = Counter()
    causes: Counter[str] = Counter()
    weighted_causes: dict[str, float] = {}
    compared = exact = within5 = 0
    w_compared = w_exact = w_within5 = 0.0
    examples: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        unit = to_unit(row, c)
        if unit.excluded:
            excluded[unit.excluded] += 1
            continue
        if unit.inconclusive:
            inconclusive[unit.inconclusive] += 1
            continue
        assert unit.household is not None
        result = calculate(unit.household, unit.options)
        if result.status == Status.INCONCLUSIVE:
            for reason in result.inconclusive_reasons:
                inconclusive[reason.split(":")[0].split(" (")[0]] += 1
            continue
        weight = float(row[c["weight"]])
        compared += 1
        w_compared += weight
        engine_cents = result.allotment_cents or 0
        usda_cents = dollars(row, c["benefit"])
        difference = abs(engine_cents - usda_cents)
        if difference == 0:
            exact += 1
            w_exact += weight
        if difference <= 500:
            within5 += 1
            w_within5 += weight
        if difference:
            why = cause(unit, result, c)
            causes[why] += 1
            weighted_causes[why] = weighted_causes.get(why, 0.0) + weight
            bucket = examples.setdefault(why, [])
            if len(bucket) < 3:
                bucket.append(
                    {
                        "HHLDNO": row[c["record_id"]],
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
            "file": csv_path.name,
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


def baseline_problems(report: dict[str, Any], baseline: dict[str, Any]) -> list[str]:
    """Why this report falls short of the recorded baseline; empty when it does not."""
    problems = []
    if report["compared"] < baseline["compared"]:
        # Units that turn INCONCLUSIVE leave both denominators, which could flatter the rates.
        problems.append(
            f"{report['compared']} units compared, fewer than the baseline's {baseline['compared']}"
        )
    if report["data"]["sha256"] != baseline["data_sha256"]:
        problems.append(
            f"data SHA-256 {report['data']['sha256']} is not the baseline's "
            f"{baseline['data_sha256']}"
        )
    for rate_name in ("exact_match_rate", "within_5_dollars_rate"):
        now, floor = report["unweighted"][rate_name], baseline[rate_name]
        if now < floor:
            problems.append(f"{rate_name} {now} is below the baseline {floor}")
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--csv", type=Path, default=CSV)
    parser.add_argument("--out", type=Path, default=OUT)
    parser.add_argument("--baseline", type=Path, help="fail if the rates fall below this file's")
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
    if args.baseline:
        problems = baseline_problems(report, json.loads(args.baseline.read_text("utf-8")))
        for problem in problems:
            print(f"BELOW BASELINE: {problem}", file=sys.stderr)
        return 1 if problems else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
