"""T-012: the excess shelter deduction is rounded once (found by E1 on QC FY2024)."""

from __future__ import annotations

from typing import Any
from unittest.mock import patch

from hypothesis import given, settings
from hypothesis import strategies as st
from recount_engine import Household, Result, Status, calculate, deductions
from recount_engine.money import Exact, round_half_up_to_dollar, subtract
from recount_engine.params import load

# A QC FY2024 unit (USDA SNAP QC public-use file): one elderly person, gross $1,637, shelter
# costs $1,912, categorically eligible. USDA's constructed values: FSSLTDED $1,193, FSBEN $217.
QC_UNIT = Household(
    fiscal_year=2024,
    unit_size=1,
    elderly_or_disabled_members=1,
    unearned_income_cents=163700,
    shelter_costs_cents=191200,
    assets_cents=0,
    categorically_eligible=True,
)


def test_half_of_income_is_not_rounded_before_subtracting() -> None:
    result = calculate(QC_UNIT)
    shelter = next(line for line in result.lines if line.id == "SNAP.SHELTER_DED")
    # $1,912 - ($1,439 / 2 = $719.50) = $1,192.50 -> $1,193, not $1,912 - $720 = $1,192.
    assert shelter.amount_cents == -119300


def test_the_qc_unit_gets_usdas_benefit() -> None:
    result = calculate(QC_UNIT)
    assert result.status == Status.ELIGIBLE
    assert result.allotment_cents == 21700


def test_rounding_once_never_gives_a_smaller_deduction() -> None:
    """costs - round(half) <= round(costs - half) for whole-dollar costs and income."""
    for adjusted in range(0, 400_000, 100):
        for costs in range(0, 300_000, 3_700):
            half = Exact.percent(adjusted, 50)
            twice = max(0, costs - round_half_up_to_dollar(half))
            over = subtract(Exact(costs), half)
            once = round_half_up_to_dollar(over) if over.numerator > 0 else 0
            assert once >= twice, (adjusted, costs)


def _shelter(result: Result) -> int:
    return -next((x.amount_cents for x in result.lines if x.id == "SNAP.SHELTER_DED"), 0)


def _rounding_twice(costs: Exact, half: Exact) -> Exact:
    """The engine before T-012: half of income rounded to whole dollars, then subtracted."""
    return subtract(costs, Exact(round_half_up_to_dollar(half)))


shelter_households: st.SearchStrategy[dict[str, Any]] = st.builds(
    dict,
    fiscal_year=st.sampled_from([2024, 2027]),
    area=st.sampled_from(["contiguous", "alaska_rural_2", "hawaii", "guam"]),
    unit_size=st.integers(min_value=1, max_value=10),
    elderly_or_disabled_members=st.integers(min_value=0, max_value=1),
    earned_income_cents=st.integers(min_value=0, max_value=400_000),
    unearned_income_cents=st.integers(min_value=0, max_value=300_000),
    medical_expenses_cents=st.integers(min_value=0, max_value=50_000),
    shelter_costs_cents=st.integers(min_value=1, max_value=400_000),
    assets_cents=st.just(0),
    categorically_eligible=st.booleans(),
)


@settings(max_examples=500, deadline=None)
@given(shelter_households)
def test_the_engine_rounds_once_and_never_pays_less_than_rounding_twice(
    fields: dict[str, Any],
) -> None:
    """Through calculate(): the deduction is the single rounding of costs minus the exact half of
    the engine's own adjusted income (capped as the rules say), and neither the deduction nor the
    allotment is ever below what the same engine gives when it rounds the half first."""
    household = Household(**fields)
    now = calculate(household)
    with patch.object(deductions, "subtract", _rounding_twice):
        before = calculate(household)

    adjusted = next(x.amount_cents for x in now.lines if x.id == "SNAP.ADJUSTED_INCOME")
    exact = subtract(Exact(household.shelter_costs_cents), Exact.percent(adjusted, 50))
    once = round_half_up_to_dollar(exact) if exact.numerator > 0 else 0
    if not household.has_elderly_or_disabled():
        cap = load(household.fiscal_year).area_amount("excess_shelter_cap", household.area)
        once = min(once, cap.cents)
    assert _shelter(now) == once
    assert _shelter(now) >= _shelter(before)
    assert now.status == before.status
    assert (now.allotment_cents or 0) >= (before.allotment_cents or 0)
