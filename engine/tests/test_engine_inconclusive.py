"""Units the federal formula cannot settle come back INCONCLUSIVE with a reason, never a guess."""

from __future__ import annotations

from typing import Any

import pytest
from recount_engine import Household, Options, Status, calculate

BASE: dict[str, Any] = {"fiscal_year": 2027, "unit_size": 2, "assets_cents": 0}


@pytest.mark.parametrize(
    ("changes", "options", "reason"),
    [
        ({"program": "mfip"}, {}, "Minnesota Family Investment Program"),
        ({"program": "ssi_cap"}, {}, "SSI Combined Application Project"),
        ({"utilities": "state_sua"}, {}, "standard utility allowance"),
        ({}, {"income_rounding": "state_tanf_procedure"}, "TANF procedure"),
        ({"child_support_paid_cents": 10000}, {}, "deduction or an exclusion"),
        ({"child_support_paid_cents": 10000}, {"child_support": "exclusion"}, "not modelled"),
        ({"initial_month": True}, {}, "prorated"),
        ({"fiscal_year": 2031}, {}, "no parameter file for fiscal year 2031"),
        ({"assets_cents": None}, {}, "assets unknown"),
        ({"earned_income_cents": 300000, "unit_size": 1}, {}, "categorical eligibility"),
    ],
)
def test_inconclusive_with_reason(
    changes: dict[str, Any], options: dict[str, Any], reason: str
) -> None:
    result = calculate(Household(**{**BASE, **changes}), Options(**options))
    assert result.status == Status.INCONCLUSIVE
    assert result.allotment_cents is None
    assert any(reason in r for r in result.inconclusive_reasons), result.inconclusive_reasons


def test_categorically_eligible_unit_needs_no_asset_figure() -> None:
    household = Household(fiscal_year=2027, unit_size=2, categorically_eligible=True)
    assert calculate(household).status == Status.ELIGIBLE


def test_a_reason_is_never_turned_into_a_guess() -> None:
    result = calculate(Household(**{**BASE, "utilities": "state_sua"}))
    assert result.lines == [] and result.allotment_cents is None


def test_assets_over_the_limit_with_categorical_eligibility_unknown() -> None:
    result = calculate(Household(fiscal_year=2027, unit_size=1, assets_cents=300001))
    assert result.status == Status.INCONCLUSIVE
    assert any("273.8(a)" in r for r in result.inconclusive_reasons)


def test_assets_over_the_limit_without_categorical_eligibility() -> None:
    household = Household(
        fiscal_year=2027, unit_size=1, assets_cents=300001, categorically_eligible=False
    )
    assert calculate(household).status == Status.INELIGIBLE


def test_more_elderly_members_than_people_is_rejected() -> None:
    from pydantic import ValidationError

    with pytest.raises(ValidationError, match="cannot exceed unit_size"):
        Household(fiscal_year=2027, unit_size=1, elderly_or_disabled_members=2)


def test_a_definite_failure_wins_over_an_unknown() -> None:
    household = Household(
        fiscal_year=2027, unit_size=1, unearned_income_cents=300000, categorically_eligible=False
    )  # assets unknown, gross income definitely too high
    result = calculate(household)
    assert result.status == Status.INELIGIBLE and result.allotment_cents == 0
    assert result.ineligible_reasons and result.inconclusive_reasons
