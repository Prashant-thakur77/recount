"""T-013: a homeless household may claim higher verified actual shelter costs (found by E2).

7 CFR 273.9(d)(6)(i) (REG-273.9-d-6-i): "a homeless household may choose to claim actual costs
under paragraph (d)(6)(ii) of this section instead of the homeless shelter deduction if actual
costs are higher and verified."
"""

from __future__ import annotations

from typing import Any

from hypothesis import given, settings
from hypothesis import strategies as st
from recount_engine import Household, Options, Result, Status, calculate

OPTION_LINE = "SNAP.HOMELESS_ACTUAL_COSTS_OPTION"

# Golden G19 to G21: one person earning $800, homeless, with shelter costs.
BASE: dict[str, Any] = {
    "fiscal_year": 2027,
    "unit_size": 1,
    "earned_income_cents": 80000,
    "homeless_shelter_deduction": True,
    "assets_cents": 0,
}


def _calc(**fields: Any) -> Result:
    return calculate(Household(**{**BASE, **fields}))


def _line(result: Result, line_id: str) -> Any:
    return next((line for line in result.lines if line.id == line_id), None)


def test_verified_higher_costs_are_claimed_instead_of_the_homeless_deduction() -> None:
    result = _calc(shelter_costs_cents=60000, shelter_costs_verified=True)
    assert result.status == Status.ELIGIBLE
    assert result.allotment_cents == 29500  # $295 with actual costs, not G06's $240
    assert _line(result, "SNAP.SHELTER_DED").amount_cents == -38900
    assert _line(result, "SNAP.NET_INCOME").amount_cents == 3400
    assert _line(result, "SNAP.HOMELESS_DED") is None
    option = _line(result, OPTION_LINE)
    assert option.excerpt_id == "REG-273.9-d-6-i"
    assert option.rule == "7 CFR 273.9(d)(6)(i)"
    assert "actual costs used" in option.note
    assert "29500" in option.note and "24000" in option.note  # both allotments are shown
    assert result.if_costs_verified_allotment_cents is None


def test_unverified_higher_costs_keep_the_homeless_deduction_and_add_a_note() -> None:
    for verified in (None, False):
        fields: dict[str, Any] = {"shelter_costs_cents": 60000}
        if verified is not None:
            fields["shelter_costs_verified"] = verified
        result = _calc(**fields)
        assert result.status == Status.ELIGIBLE
        assert result.allotment_cents == 24000  # unchanged: G06's amount
        assert _line(result, "SNAP.HOMELESS_DED").amount_cents == -20566
        assert _line(result, "SNAP.SHELTER_DED") is None
        assert _line(result, "SNAP.NET_INCOME").amount_cents == 21700
        assert result.if_costs_verified_allotment_cents == 29500
        option = _line(result, OPTION_LINE)
        assert option.excerpt_id == "REG-273.9-d-6-i"
        assert "29500" in option.note and "24000" in option.note
        assert "not verified" in option.note


def test_verified_lower_costs_keep_the_homeless_deduction() -> None:
    result = _calc(shelter_costs_cents=30000, shelter_costs_verified=True)
    assert result.allotment_cents == 24000  # actual costs would give $205
    assert _line(result, "SNAP.HOMELESS_DED").amount_cents == -20566
    assert _line(result, "SNAP.SHELTER_DED") is None
    option = _line(result, OPTION_LINE)
    assert "homeless shelter deduction kept" in option.note
    assert "20500" in option.note and "24000" in option.note
    assert result.if_costs_verified_allotment_cents is None


def test_unverified_lower_costs_add_nothing() -> None:
    result = _calc(shelter_costs_cents=30000)
    assert result.allotment_cents == 24000
    assert _line(result, OPTION_LINE) is None
    assert result.if_costs_verified_allotment_cents is None


def test_verification_changes_nothing_without_the_homeless_deduction() -> None:
    fields = {**BASE, "homeless_shelter_deduction": False, "shelter_costs_cents": 60000}
    plain = calculate(Household(**fields))
    verified = calculate(Household(**fields, shelter_costs_verified=True))
    assert plain == verified
    assert _line(plain, OPTION_LINE) is None
    assert plain.if_costs_verified_allotment_cents is None


def test_verified_costs_can_make_the_household_eligible() -> None:
    # One elderly person (no gross test), unearned $2,000, not categorically eligible.
    # Homeless: $2,000 - $217 - $205.66 = $1,577.34 -> $1,577 > $1,330: ineligible.
    # Actual: $1,783; $1,500 - $891.50 = $608.50 -> $609 (no cap); net $1,174 <= $1,330;
    # 30% = $352.20 -> $353 > $306, so $0, raised to the $25 minimum for one person.
    fields = {
        **BASE,
        "elderly_or_disabled_members": 1,
        "earned_income_cents": 0,
        "unearned_income_cents": 200000,
        "shelter_costs_cents": 150000,
        "categorically_eligible": False,
    }
    unverified = calculate(Household(**fields))
    assert unverified.status == Status.INELIGIBLE
    assert unverified.allotment_cents == 0
    assert unverified.if_costs_verified_allotment_cents == 2500
    verified = calculate(Household(**fields, shelter_costs_verified=True))
    assert verified.status == Status.ELIGIBLE
    assert verified.allotment_cents == 2500
    assert _line(verified, "SNAP.NET_INCOME").amount_cents == 117400


# Two E2 rows (evals/disagreements.md, class "homeless deduction: oracle takes the higher excess
# shelter deduction"). With their costs verified, the engine reaches the oracle's amount.
E2_ROWS: list[tuple[str, dict[str, Any], tuple[Status, int], tuple[Status, int]]] = [
    (
        "H00086",
        {
            "fiscal_year": 2027, "area": "hawaii", "unit_size": 20,
            "elderly_or_disabled_members": 1, "earned_income_cents": 383500,
            "dependent_care_cents": 6000, "shelter_costs_cents": 353038,
            "homeless_shelter_deduction": True, "assets_cents": 150000,
            "categorically_eligible": True,
        },
        (Status.ELIGIBLE, 555400),
        (Status.ELIGIBLE, 615300),
    ),
    (
        "H06040",
        {
            "fiscal_year": 2027, "area": "hawaii", "unit_size": 2,
            "unearned_income_cents": 264711, "shelter_costs_cents": 218443,
            "homeless_shelter_deduction": True, "assets_cents": 300000,
            "categorically_eligible": False,
        },
        (Status.INELIGIBLE, 0),
        (Status.ELIGIBLE, 51100),
    ),
]  # fmt: skip


def test_e2_rows_reach_the_oracle_when_costs_are_verified() -> None:
    for row_id, fields, before, oracle in E2_ROWS:
        unverified = calculate(Household(**fields))
        assert (unverified.status, unverified.allotment_cents) == before, row_id
        assert unverified.if_costs_verified_allotment_cents == oracle[1], row_id
        verified = calculate(Household(**fields, shelter_costs_verified=True))
        assert (verified.status, verified.allotment_cents) == oracle, row_id


def test_a_household_that_does_not_state_verification_dumps_as_before() -> None:
    """The lookback hands recorded households to earlier engine releases, which forbid unknown
    fields, and hashes their dumps; neither may change for a household that never set it."""
    plain = Household(**BASE, shelter_costs_cents=60000)
    assert "shelter_costs_verified" not in plain.model_dump()
    assert "shelter_costs_verified" not in plain.model_dump(mode="json")
    stated = Household(**BASE, shelter_costs_cents=60000, shelter_costs_verified=False)
    assert stated.model_dump()["shelter_costs_verified"] is False
    assert Household(**stated.model_dump()) == stated


AREAS = ["contiguous", "guam", "virgin_islands", "alaska_urban", "alaska_rural_1",
         "alaska_rural_2", "hawaii"]  # fmt: skip
money = st.integers(min_value=0, max_value=800_000)
homeless_households: st.SearchStrategy[dict[str, Any]] = st.builds(
    dict,
    fiscal_year=st.sampled_from([2024, 2027]),
    area=st.sampled_from(AREAS),
    unit_size=st.integers(min_value=1, max_value=22),
    elderly_or_disabled_members=st.integers(min_value=0, max_value=1),
    earned_income_cents=money,
    unearned_income_cents=money,
    dependent_care_cents=st.integers(min_value=0, max_value=100_000),
    medical_expenses_cents=st.integers(min_value=0, max_value=150_000),
    shelter_costs_cents=st.integers(min_value=0, max_value=500_000),
    homeless_shelter_deduction=st.just(True),
    assets_cents=st.sampled_from([None, 0, 500_000]),
    categorically_eligible=st.sampled_from([None, True, False]),
)


def _paid(result: Result) -> int:
    if result.status != Status.ELIGIBLE:
        return 0  # an ineligible or unsettled result pays nothing
    return result.allotment_cents or 0


@settings(max_examples=500, deadline=None)
@given(homeless_households, st.sampled_from(["round_30pct_up", "round_allotment_down"]))
def test_verification_never_lowers_a_benefit_and_the_note_names_the_verified_amount(
    fields: dict[str, Any], rounding: str
) -> None:
    options = Options(net_30pct_rounding=rounding)  # type: ignore[arg-type]
    unverified = calculate(Household(**fields), options)
    verified = calculate(Household(**fields, shelter_costs_verified=True), options)
    assert _paid(verified) >= _paid(unverified)
    if unverified.status == Status.ELIGIBLE:
        assert verified.status == Status.ELIGIBLE
    hint = unverified.if_costs_verified_allotment_cents
    if hint is None:
        # Without a higher amount to claim, verification changes neither status nor amount.
        assert (verified.status, verified.allotment_cents) == (
            unverified.status,
            unverified.allotment_cents,
        )
    else:
        assert verified.status == Status.ELIGIBLE
        assert hint == verified.allotment_cents
        assert hint > _paid(unverified)
