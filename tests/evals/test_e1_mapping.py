"""E1 maps QC rows to engine households the way the codebook map says."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from recount_engine import Status, calculate

from evals.e1_qc_fidelity import cause, dollars, to_unit

ROOT = Path(__file__).resolve().parents[2]


def _row(**overrides: str) -> dict[str, str]:
    row = {
        "HHLDNO": "1", "STATE": "9", "FSUSIZE": "1", "FSNELDER": "1", "FSNDIS": "0",
        "FSEARN": "0", "FSUNEARN": "1637", "FSDEPDED": "0", "FSCSDED": "0", "EXCL_FSCSDED": "0",
        "FSMEDEXP": "0", "FSSLTEXP": "1912", "HOMEDED": "1", "FSASSET": "0", "CAT_ELIG": "2",
        "MN_FIP": "0", "SSI_CAP": "0", "BENMAX": "291", "FYWGT": "1", "FSBEN": "217",
        "FSGRINC": "1637", "FSERNDED": "0", "FSSTDDED": "198", "FSMEDDED": "0",
        "HOMELESS_DED": "0", "FSSLTDED": "1193", "FSNETINC": "246",
    }  # fmt: skip
    return {**row, **overrides}


def test_whole_dollars_become_cents_and_missing_is_zero() -> None:
    assert dollars({"X": "1637"}, "X") == 163700
    assert dollars({"X": "."}, "X") == 0 and dollars({"X": ""}, "X") == 0


def test_exclusions() -> None:
    assert to_unit(_row(MN_FIP="1")).excluded
    assert to_unit(_row(SSI_CAP="2")).excluded and to_unit(_row(SSI_CAP="3")).excluded
    assert to_unit(_row(SSI_CAP="1")).excluded is None


def test_medical_expenses_add_back_the_35_dollars() -> None:
    unit = to_unit(_row(FSMEDEXP="130"))
    assert unit.household is not None and unit.household.medical_expenses_cents == 16500


def test_excluded_child_support_is_inconclusive_not_guessed() -> None:
    unit = to_unit(_row(EXCL_FSCSDED="65"))
    assert unit.household is not None
    assert calculate(unit.household, unit.options).status == Status.INCONCLUSIVE


def test_alaska_tier_is_matched_from_benmax() -> None:
    unit = to_unit(_row(STATE="2", FSUSIZE="1", BENMAX="477"))
    assert unit.household is not None and unit.household.area == "alaska_rural_1"
    assert to_unit(_row(STATE="2", BENMAX="12345")).excluded


def test_the_shelter_example_now_matches_usda_exactly() -> None:
    """Before T-012 this unit was the first example of the shelter double-rounding cause."""
    unit = to_unit(_row())
    assert unit.household is not None
    result = calculate(unit.household, unit.options)
    assert result.allotment_cents == dollars(unit.row, "FSBEN") == 21700


def test_published_results_explain_every_mismatch() -> None:
    report: dict[str, Any] = json.loads((ROOT / "evals/results/e1.json").read_text("utf-8"))
    explained = sum(v["units"] for v in report["mismatch_causes"].values())
    assert explained == report["unweighted"]["mismatches"]
    baseline = json.loads((ROOT / "evals/baseline.json").read_text("utf-8"))
    assert report["unweighted"]["exact_match_rate"] >= baseline["exact_match_rate"]


def test_a_mismatch_whose_mechanism_does_not_check_out_is_unexplained() -> None:
    unit = to_unit(_row(FSSLTDED="1000"))  # neither USDA's single rounding nor the engine's
    assert unit.household is not None
    assert cause(unit, calculate(unit.household, unit.options)) == (
        "unexplained: excess shelter deduction"
    )
