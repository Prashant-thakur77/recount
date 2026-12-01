"""Properties over many generated households (hypothesis)."""

from __future__ import annotations

from typing import Any

from hypothesis import given, settings
from hypothesis import strategies as st
from recount_engine import Household, Options, Status, calculate
from recount_engine.params import load

AREAS = ["contiguous", "guam", "virgin_islands", "alaska_urban", "alaska_rural_1",
         "alaska_rural_2", "hawaii"]  # fmt: skip
money = st.integers(min_value=0, max_value=1_200_000)


def _members_fit(fields: dict[str, Any]) -> bool:
    return bool(fields["elderly_or_disabled_members"] <= fields["unit_size"])


households: st.SearchStrategy[dict[str, Any]] = st.builds(
    dict,
    fiscal_year=st.just(2027),
    area=st.sampled_from(AREAS),
    unit_size=st.integers(min_value=1, max_value=22),
    elderly_or_disabled_members=st.integers(min_value=0, max_value=2),
    earned_income_cents=money,
    unearned_income_cents=money,
    dependent_care_cents=st.integers(min_value=0, max_value=200_000),
    medical_expenses_cents=st.integers(min_value=0, max_value=200_000),
    shelter_costs_cents=st.integers(min_value=0, max_value=400_000),
    homeless_shelter_deduction=st.booleans(),
    assets_cents=st.integers(min_value=0, max_value=600_000),
    categorically_eligible=st.sampled_from([True, False]),
).filter(_members_fit)


def _max(fields: dict[str, Any]) -> int:
    return load(2027).max_allotment(fields["area"], fields["unit_size"]).cents


@settings(max_examples=400, deadline=None)
@given(households)
def test_allotment_is_never_negative_nor_above_the_maximum(fields: dict[str, Any]) -> None:
    result = calculate(Household(**fields))
    assert result.status in (Status.ELIGIBLE, Status.INELIGIBLE)
    assert result.allotment_cents is not None
    assert 0 <= result.allotment_cents <= _max(fields)
    assert result.allotment_cents % 100 == 0


@settings(max_examples=300, deadline=None)
@given(households, st.integers(min_value=1, max_value=300_000))
def test_more_income_never_raises_the_allotment(fields: dict[str, Any], extra: int) -> None:
    before = calculate(Household(**fields)).allotment_cents
    richer = {**fields, "unearned_income_cents": fields["unearned_income_cents"] + extra}
    after = calculate(Household(**richer)).allotment_cents
    assert before is not None and after is not None
    assert after <= before


@settings(max_examples=300, deadline=None)
@given(households)
def test_both_federal_30pct_rounding_options_agree(fields: dict[str, Any]) -> None:
    """Maximum allotments are whole dollars, so floor(max - 0.3n) == max - ceil(0.3n)."""
    up = calculate(Household(**fields), Options(net_30pct_rounding="round_30pct_up"))
    down = calculate(Household(**fields), Options(net_30pct_rounding="round_allotment_down"))
    assert up.allotment_cents == down.allotment_cents


@settings(max_examples=300, deadline=None)
@given(households)
def test_benefit_lines_always_sum_to_the_allotment(fields: dict[str, Any]) -> None:
    result = calculate(Household(**fields))
    benefit = sum(line.amount_cents for line in result.lines if line.kind == "benefit")
    assert benefit == result.allotment_cents
