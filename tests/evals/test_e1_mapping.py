"""E1 maps QC rows to engine households the way the codebook map says."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Any

import pytest
from recount_engine import Status, calculate

from evals import e1_qc_fidelity as e1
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
    unmatched = to_unit(_row(STATE="2", BENMAX="12345"))
    assert unmatched.excluded is None and unmatched.household is None
    assert unmatched.inconclusive and "Alaska" in unmatched.inconclusive


def test_an_unmatched_alaska_unit_is_reported_as_inconclusive_not_excluded(tmp_path: Path) -> None:
    """TARGETS.md declares only the MFIP and SSI-CAP exclusions; other units stay counted."""
    sample = tmp_path / "sample.csv"
    rows = [_row(), _row(HHLDNO="2", STATE="2", BENMAX="12345")]
    sample.write_text(
        ",".join(rows[0]) + "\n" + "".join(",".join(r.values()) + "\n" for r in rows),
        encoding="utf-8",
    )
    report = e1.evaluate(sample)
    assert report["excluded"] == {}
    assert report["inconclusive"]["units"] == 1
    assert report["inconclusive"]["share_of_eligible_population"] == 0.5
    assert any("Alaska" in reason for reason in report["inconclusive"]["reasons"])
    assert report["compared"] == 1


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


MAP_PATH = ROOT / "data/qc/codebook_map.yaml"


def test_e1_reads_the_columns_the_codebook_map_names(tmp_path: Path) -> None:
    """Renaming a variable in the map changes which column E1 reads."""
    text = MAP_PATH.read_text("utf-8").replace("  FSEARN:", "  ALT_EARN:", 1)
    renamed = tmp_path / "codebook_map.yaml"
    renamed.write_text(text, encoding="utf-8")
    columns = e1.columns(renamed)
    assert columns["earned_income"] == "ALT_EARN"
    unit = e1.to_unit(_row(FSEARN="0", ALT_EARN="500"), columns=columns)
    assert unit.household is not None and unit.household.earned_income_cents == 50000
    assert e1.columns()["earned_income"] == "FSEARN"


def test_the_map_names_every_column_e1_reads(tmp_path: Path) -> None:
    columns = e1.columns()
    assert set(columns) == set(e1.ROLES)
    lines = MAP_PATH.read_text("utf-8").splitlines()
    without = tmp_path / "codebook_map.yaml"
    without.write_text(
        "\n".join(x for x in lines if not x.startswith("  FSUNEARN:")) + "\n", encoding="utf-8"
    )
    with pytest.raises(ValueError, match="unearned_income"):
        e1.columns(without)


@pytest.mark.parametrize("missing", ["", "."])
def test_unknown_categorical_eligibility_stays_unknown(missing: str) -> None:
    row = _row(CAT_ELIG=missing, FSUNEARN="3000", FSNELDER="0")  # over the gross limit
    unit = to_unit(row)
    assert unit.household is not None and unit.household.categorically_eligible is None
    result = calculate(unit.household, unit.options)
    assert result.status == Status.INCONCLUSIVE


def test_recorded_categorical_eligibility_is_kept() -> None:
    for code, expected in (("0", False), ("1", True), ("2", True), ("3", True)):
        unit = to_unit(_row(CAT_ELIG=code))
        assert unit.household is not None and unit.household.categorically_eligible is expected


def test_the_report_names_the_file_it_read(tmp_path: Path) -> None:
    sample = tmp_path / "sample.csv"
    row = _row()
    sample.write_text(",".join(row) + "\n" + ",".join(row.values()) + "\n", encoding="utf-8")
    report = e1.evaluate(sample)
    assert report["data"]["file"] == "sample.csv"
    assert report["data"]["sha256"] == hashlib.sha256(sample.read_bytes()).hexdigest()


BASELINE: dict[str, Any] = json.loads((ROOT / "evals/baseline.json").read_text("utf-8"))


def _report(
    exact: float, within5: float, sha: str, compared: int = BASELINE["compared"]
) -> dict[str, Any]:
    return {
        "data": {"sha256": sha},
        "compared": compared,
        "unweighted": {"exact_match_rate": exact, "within_5_dollars_rate": within5},
    }


def test_a_lower_exact_match_rate_fails_the_baseline() -> None:
    sha = BASELINE["data_sha256"]
    ok = _report(BASELINE["exact_match_rate"], BASELINE["within_5_dollars_rate"], sha)
    assert e1.baseline_problems(ok, BASELINE) == []
    lower = _report(BASELINE["exact_match_rate"] - 0.000001, BASELINE["within_5_dollars_rate"], sha)
    assert e1.baseline_problems(lower, BASELINE)
    lower5 = _report(BASELINE["exact_match_rate"], BASELINE["within_5_dollars_rate"] - 0.01, sha)
    assert e1.baseline_problems(lower5, BASELINE)


def test_fewer_compared_units_fail_the_baseline() -> None:
    """Units that turn INCONCLUSIVE leave both rate denominators, so the count is checked too."""
    sha = BASELINE["data_sha256"]
    rates = (BASELINE["exact_match_rate"], BASELINE["within_5_dollars_rate"])
    assert e1.baseline_problems(_report(*rates, sha, BASELINE["compared"] - 1), BASELINE)


def test_a_different_data_file_fails_the_baseline() -> None:
    other = _report(BASELINE["exact_match_rate"], BASELINE["within_5_dollars_rate"], "0" * 64)
    assert e1.baseline_problems(other, BASELINE)


def test_the_current_engine_meets_the_baseline() -> None:
    """Recomputes E1 with the engine as it is now, not the committed results file."""
    if not e1.CSV.exists():
        if os.environ.get("RECOUNT_REQUIRE_QC"):
            pytest.fail(f"{e1.CSV} is missing: run make qc-download")
        pytest.skip(
            "QC FY2024 data not downloaded (make qc-download); CI's qc-fidelity job runs it"
        )
    report = e1.evaluate()
    assert e1.baseline_problems(report, BASELINE) == []
