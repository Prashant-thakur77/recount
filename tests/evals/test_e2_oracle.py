"""E2 maps households to the oracle, converts its money to cents and triages honestly.

Everything above the `needs the oracle` section runs without the oracle installed.
"""

from __future__ import annotations

import ast
import json
import math
import tomllib
from pathlib import Path
from typing import Any

import pytest
from recount_engine import Household, Options, calculate

from evals.e2_oracle import (
    AREAS,
    CENTS_FIRST,
    COMBINED,
    CONTIGUOUS_STATE,
    ENGINE_CONFIG,
    HOMELESS_HIGHER_COSTS,
    HOMELESS_NO_COSTS,
    MONTH,
    ORACLE_CONFIG,
    ROUNDING,
    YEAR,
    OracleValueError,
    agrees,
    engine_outcome,
    oracle_annual_dollars,
    oracle_dollars,
    rederive,
    situation,
    to_cents,
    triage,
    unmappable,
    whole_cents,
)
from tools.compare_engines import golden_records
from tools.corpus import corpus

ROOT = Path(__file__).resolve().parents[2]
RESULTS = ROOT / "evals" / "results" / "e2.json"
DISAGREEMENTS = ROOT / "evals" / "disagreements.md"


def _household(**fields: Any) -> Household:
    return Household(**{"fiscal_year": 2027, "unit_size": 1, "assets_cents": 0, **fields})


# --- money at the oracle boundary -----------------------------------------------------------


def test_cents_go_to_the_oracle_as_dollars_and_annual_amounts_are_twelve_months() -> None:
    assert oracle_dollars(177_900) == 1779.0
    assert oracle_dollars(20_566) == 205.66
    assert oracle_annual_dollars(123_457) == 14_814.84
    assert oracle_annual_dollars(0) == 0.0


def test_single_precision_noise_comes_back_as_exact_cents() -> None:
    assert to_cents(355.8000183105469) == 35_580  # 20% of $1,779 in float32
    assert to_cents(1154.199951171875) == 115_420
    assert to_cents(205.66000366210938) == 20_566
    assert to_cents(0.0) == 0


def test_sub_cent_intermediates_round_half_up_to_the_cent() -> None:
    assert to_cents(461.874) == 46_187
    assert to_cents(0.125) == 13  # exactly representable: a true half cent rounds up


def test_rounded_oracle_amounts_must_be_whole_cents() -> None:
    assert whole_cents(673.0) == 67_300
    assert whole_cents(3887.0000004) == 388_700
    with pytest.raises(OracleValueError):
        whole_cents(233.496)


@pytest.mark.parametrize("bad", [math.nan, math.inf, -0.01])
def test_impossible_oracle_amounts_are_refused(bad: float) -> None:
    with pytest.raises(OracleValueError):
        to_cents(bad)


# --- mapping ----------------------------------------------------------------------------------


def test_situation_maps_each_input_once_to_the_right_entity() -> None:
    household = _household(
        unit_size=3,
        elderly_or_disabled_members=1,
        earned_income_cents=177_900,
        unearned_income_cents=5_050,
        dependent_care_cents=5_200,
        medical_expenses_cents=10_000,
        shelter_costs_cents=128_300,
        child_support_paid_cents=1_000,
        assets_cents=150_000,
        categorically_eligible=None,
    )
    built = situation([("X", household)])
    people = built["people"]
    assert list(people) == ["X/p0", "X/p1", "X/p2"]
    assert [p["age"][YEAR] for p in people.values()] == [70, 30, 30]
    assert all(p["is_snap_excluded_member"] == {MONTH: False} for p in people.values())
    assert all(p["medical_expense_health_insurance_premiums"] == {YEAR: 0} for p in people.values())
    first = people["X/p0"]
    assert first["rent"] == {YEAR: 15_396.0}
    assert first["other_medical_expenses"] == {YEAR: 1_200.0}
    assert first["child_support_expense"] == {YEAR: 120.0}
    assert first["bank_account_assets"] == {YEAR: 1_500.0}
    assert "rent" not in people["X/p1"]
    unit = built["spm_units"]["X/s"]
    assert unit["snap_earned_income"] == {MONTH: 1779.0}
    assert unit["snap_unearned_income"] == {MONTH: 50.5}
    assert unit["childcare_expenses"] == {YEAR: 624.0}
    assert unit["meets_snap_categorical_eligibility"] == {MONTH: False}
    home = built["households"]["X/h"]
    assert home["state_code"] == {YEAR: CONTIGUOUS_STATE}
    assert home["snap_region"] == {YEAR: "CONTIGUOUS_US"}
    assert home["is_homeless"] == {YEAR: False}
    for group in ("tax_units", "families", "spm_units", "households"):
        assert all(entry["members"] == list(people) for entry in built[group].values())


def test_every_area_has_a_state_and_region_and_alaska_keeps_its_tier() -> None:
    assert set(AREAS) == {
        "contiguous",
        "guam",
        "virgin_islands",
        "alaska_urban",
        "alaska_rural_1",
        "alaska_rural_2",
        "hawaii",
    }
    built = situation([("A", _household(area="alaska_rural_2"))])
    assert built["households"]["A/h"]["state_code"] == {YEAR: "AK"}
    assert built["households"]["A/h"]["snap_region"] == {YEAR: "AK_RURAL_2"}


def test_categorical_eligibility_and_homelessness_are_passed_through() -> None:
    built = situation(
        [("C", _household(categorically_eligible=True, homeless_shelter_deduction=True))]
    )
    assert built["spm_units"]["C/s"]["meets_snap_categorical_eligibility"] == {MONTH: True}
    assert built["households"]["C/h"]["is_homeless"] == {YEAR: True}


def test_premium_imputation_can_be_switched_on_for_the_sensitivity_run() -> None:
    built = situation([("P", _household(elderly_or_disabled_members=1))], impute_premiums=True)
    assert "medical_expense_health_insurance_premiums" not in built["people"]["P/p0"]


def test_households_from_different_records_never_share_an_entity() -> None:
    built = situation([("A", _household(unit_size=2)), ("B", _household(unit_size=2))])
    assert len(built["people"]) == 4
    assert built["spm_units"]["A/s"]["members"] == ["A/p0", "A/p1"]
    assert built["spm_units"]["B/s"]["members"] == ["B/p0", "B/p1"]


@pytest.mark.parametrize(
    ("fields", "options"),
    [
        ({"program": "mfip"}, {}),
        ({"utilities": "state_sua"}, {}),
        ({"initial_month": True}, {}),
        ({}, {"income_rounding": "state_tanf_procedure"}),
        ({"child_support_paid_cents": 100}, {}),
        ({"child_support_paid_cents": 100}, {"child_support": "exclusion"}),
        ({"fiscal_year": 2024}, {}),
    ],
)
def test_what_the_oracle_cannot_be_told_without_guessing_is_refused(
    fields: dict[str, Any], options: dict[str, Any]
) -> None:
    assert unmappable(_household(**fields), Options(**options))


def test_child_support_as_a_deduction_is_mappable() -> None:
    household = _household(child_support_paid_cents=100)
    assert unmappable(household, Options(child_support="deduction")) is None


# --- re-derivation and triage -----------------------------------------------------------------


def test_engine_configuration_reproduces_the_engine_on_golden_and_a_corpus_sample() -> None:
    records = golden_records() + corpus(20270, 400)
    checked = 0
    for record in records:
        household, options = Household(**record["household"]), Options(**record["options"])
        result = calculate(household, options)
        if result.status.value == "INCONCLUSIVE" or unmappable(household, options):
            continue
        assert agrees(rederive(household, options, *ENGINE_CONFIG), engine_outcome(result)), record
        checked += 1
    assert checked > 300


def test_oracle_configuration_on_worked_examples() -> None:
    # G06: no shelter costs, so the oracle grants no homeless deduction.
    g06 = _household(earned_income_cents=80_000, homeless_shelter_deduction=True)
    assert rederive(g06, Options(), *ORACLE_CONFIG)["allotment_cents"] == 17_900
    # $2,309.37 earned in Alaska Urban, 20 people, capped shelter: exact net $233.496.
    cents_first = Household(
        fiscal_year=2027,
        area="alaska_urban",
        unit_size=20,
        earned_income_cents=230_937,
        shelter_costs_cents=231_700,
        assets_cents=300_000,
    )
    assert rederive(cents_first, Options(), "once", "flag")["net_income_cents"] == 23_300
    assert rederive(cents_first, Options(), *ORACLE_CONFIG)["net_income_cents"] == 23_400


def _oracle_row(household: Household, options: Options, outcome: dict[str, Any]) -> dict[str, Any]:
    """A minimal oracle row: the outcome given, and step values that never match the engine."""
    row: dict[str, Any] = {
        name: -1
        for name in (
            "snap_gross_income",
            "snap_earned_income_deduction",
            "snap_standard_deduction",
            "snap_excess_medical_expense_deduction",
            "snap_dependent_care_deduction",
            "snap_child_support_deduction",
            "snap_excess_shelter_expense_deduction",
            "snap_max_allotment",
        )
    }
    row["is_snap_eligible"] = outcome["status"] == "ELIGIBLE"
    row["snap_if_takes_up"] = outcome["allotment_cents"]
    row["snap_net_income"] = outcome["net_income_cents"]
    return row


def _triage(household: Household, outcome: dict[str, Any], options: Options | None = None) -> str:
    options = options or Options()
    result = calculate(household, options)
    return triage(household, options, result, _oracle_row(household, options, outcome))


def test_homeless_classes_are_named_only_when_the_oracle_rule_reproduces_the_oracle() -> None:
    g06 = _household(earned_income_cents=80_000, homeless_shelter_deduction=True)
    assert _triage(g06, rederive(g06, Options(), *ORACLE_CONFIG)) == HOMELESS_NO_COSTS
    costly = _household(
        earned_income_cents=80_000, shelter_costs_cents=150_000, homeless_shelter_deduction=True
    )
    assert _triage(costly, rederive(costly, Options(), *ORACLE_CONFIG)) == HOMELESS_HIGHER_COSTS


def test_rounding_classes() -> None:
    # $1,003.38 earned: the engine rounds earnings, the 20% deduction and the shelter excess
    # to whole dollars ($90 net); exact cents to the end give $91.056, so $91 net and $1 less.
    odd = _household(unit_size=2, earned_income_cents=100_338, shelter_costs_cents=78_750)
    once = rederive(odd, Options(), "once", "flag")
    assert once["allotment_cents"] == 53_400
    assert rederive(odd, Options(), *ENGINE_CONFIG)["allotment_cents"] == 53_500
    assert _triage(odd, once) == ROUNDING
    cents_first = Household(
        fiscal_year=2027,
        area="alaska_urban",
        unit_size=20,
        earned_income_cents=230_937,
        shelter_costs_cents=231_700,
        assets_cents=300_000,
    )
    assert _triage(cents_first, rederive(cents_first, Options(), *ORACLE_CONFIG)) == CENTS_FIRST


def test_both_mechanisms_together_get_their_own_class() -> None:
    household = _household(
        unit_size=3,
        earned_income_cents=95_437,
        unearned_income_cents=71_337,
        shelter_costs_cents=164_879,
        homeless_shelter_deduction=True,
    )
    oracle = rederive(household, Options(), *ORACLE_CONFIG)
    assert not agrees(oracle, rederive(household, Options(), "each_step", "oracle"))
    assert not agrees(oracle, rederive(household, Options(), "once", "flag"))
    assert _triage(household, oracle) == COMBINED


def test_a_mechanism_must_reproduce_the_net_income_not_just_the_allotment() -> None:
    g06 = _household(earned_income_cents=80_000, homeless_shelter_deduction=True)
    oracle = rederive(g06, Options(), *ORACLE_CONFIG)
    assert _triage(g06, oracle) == HOMELESS_NO_COSTS
    wrong_net = {**oracle, "net_income_cents": oracle["net_income_cents"] + 100}
    assert _triage(g06, wrong_net).startswith("unexplained: re-derivation does not reproduce")


def test_triage_refuses_rows_that_agree() -> None:
    g02 = _household()
    with pytest.raises(ValueError):
        _triage(g02, {"status": "ELIGIBLE", "allotment_cents": 30_600, "net_income_cents": 0})


def test_a_difference_no_mechanism_explains_stays_unexplained() -> None:
    g02 = _household()  # one person, no income: the engine gives $306
    made_up = {"status": "ELIGIBLE", "allotment_cents": 30_500, "net_income_cents": 0}
    assert _triage(g02, made_up).startswith("unexplained: re-derivation does not reproduce")


# --- the oracle stays eval-only ---------------------------------------------------------------


def _imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module)
    return names


@pytest.mark.parametrize("directory", ["engine", "api", "lookback"])
def test_product_code_never_imports_the_oracle(directory: str) -> None:
    for path in (ROOT / directory).rglob("*.py"):
        if ".venv" in path.parts or "node_modules" in path.parts:
            continue
        oracle = {name for name in _imports(path) if name.split(".")[0].startswith("policyengine")}
        assert not oracle, f"{path.relative_to(ROOT)} imports {oracle}"


def test_the_oracle_is_only_in_its_own_dependency_group() -> None:
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    engine = tomllib.loads((ROOT / "engine" / "pyproject.toml").read_text(encoding="utf-8"))
    runtime = project["project"]["dependencies"] + engine["project"].get("dependencies", [])
    assert not [d for d in runtime if d.startswith("policyengine")]
    groups = project["dependency-groups"]
    assert [d for d in groups["oracle"] if d.startswith("policyengine-us")]
    others = [d for group, deps in groups.items() if group != "oracle" for d in deps]
    assert not [d for d in others if "policyengine" in d]


# --- the published results ----------------------------------------------------------------------


def test_every_engine_oracle_class_in_the_results_is_triaged_in_disagreements_md() -> None:
    results = json.loads(RESULTS.read_text(encoding="utf-8"))
    triaged = DISAGREEMENTS.read_text(encoding="utf-8")
    for name, stats in results["engine_oracle_classes"].items():
        assert not name.startswith("unexplained"), f"{stats['rows']} rows are unexplained"
        assert f"`{name}`" in triaged, f"class not triaged in disagreements.md: {name}"
    assert isinstance(results["question"], str)
    from evals.e2_oracle import headline

    assert results["headline"] == headline(results)
    assert all(item["unit"] in ("rate", "count", "cents", "text") for item in results["headline"])
    assert results["results"]["golden"]["engine_reference"]["agreement_rate"] == 1.0
    assert results["results"]["corpus"]["engine_reference"]["agreement_rate"] == 1.0


# --- needs the oracle (skipped when the oracle group is not installed) --------------------------


def test_oracle_agrees_with_the_cbpp_golden_household() -> None:
    pytest.importorskip("policyengine_us")
    from evals.e2_oracle import oracle_outcome, run_oracle

    g01 = next(r for r in golden_records() if r["id"].startswith("G01"))
    rows = run_oracle([("G01", Household(**g01["household"]))])
    assert oracle_outcome(rows["G01"]) == {
        "status": "ELIGIBLE",
        "allotment_cents": 67_300,
        "net_income_cents": 44_800,
    }
    assert rows["G01"]["snap_utility_allowance"] == 0


def test_simulated_states_apply_the_federal_defaults() -> None:
    pytest.importorskip("policyengine_us")
    from evals.e2_oracle import state_checks

    checks = state_checks()
    assert all(check["matches_federal_defaults"] for check in checks.values()), checks


def test_state_formula_is_observed_in_the_oracle() -> None:
    pytest.importorskip("policyengine_us")
    from evals.e2_oracle import state_formula

    # State SNAP code the oracle carries: a State variable that runs, or a State minimum.
    assert state_formula("CA")["state_snap_formulas_run"]
    assert state_formula("DC")["minimum_allotment_differs"]
    assert state_formula("MD")["minimum_allotment_differs"]
    assert state_formula("NJ")["minimum_allotment_differs"]
    for state in ("CA", "DC", "IA", "MD", "NJ", "WI"):
        assert state_formula(state)["state_formula"], state
    assert not state_formula(CONTIGUOUS_STATE)["state_formula"]


def test_a_state_formula_in_a_simulated_state_fails_the_state_check(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pytest.importorskip("policyengine_us")
    import evals.e2_oracle as e2

    def observed(state: str) -> dict[str, Any]:
        return {"state_formula": state == CONTIGUOUS_STATE}

    monkeypatch.setattr(e2, "state_formula", observed)
    checks = e2.state_checks()
    assert checks[CONTIGUOUS_STATE]["observed"]["state_formula"] is True
    assert checks[CONTIGUOUS_STATE]["matches_federal_defaults"] is False
    assert all(checks[s]["matches_federal_defaults"] for s in checks if s != CONTIGUOUS_STATE)
