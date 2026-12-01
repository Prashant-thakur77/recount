"""Gross income: 7 CFR 273.10(e)(1)(i)(A)."""

from __future__ import annotations

from recount_engine.explain import Explanation
from recount_engine.household import Household
from recount_engine.money import Cents, round_half_up_to_dollar


def gross_income(household: Household, explanation: Explanation) -> tuple[Cents, Cents]:
    """Returns (gross income, earned income), each rounded to whole dollars.

    Under 7 CFR 273.10(e)(1)(ii)(A) each income calculation is rounded to the nearest dollar
    (1 to 49 cents down, 50 to 99 cents up).
    """
    earned = round_half_up_to_dollar(household.earned_income_cents)
    unearned = round_half_up_to_dollar(household.unearned_income_cents)
    gross = explanation.add(
        "SNAP.GROSS_INCOME",
        earned + unearned,
        rounding="ROUND.INCOME_WHOLE_DOLLAR",
        note=f"earned {earned} + unearned {unearned} cents",
    )
    return gross, earned
