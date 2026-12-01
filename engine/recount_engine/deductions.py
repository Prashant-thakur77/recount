"""Deductions and net income: 7 CFR 273.9(d) in the order of 273.10(e)(1)(i)(B) to (I)."""

from __future__ import annotations

from dataclasses import dataclass

from recount_engine.explain import Explanation
from recount_engine.household import Household, Options
from recount_engine.money import Cents, Exact, round_half_up_to_dollar, subtract
from recount_engine.params import Params, regulatory


@dataclass(frozen=True)
class NetIncome:
    adjusted_income: Cents
    shelter_deduction: Cents
    net_income: Cents


def net_income(
    household: Household,
    options: Options,
    params: Params,
    gross: Cents,
    earned: Cents,
    explanation: Explanation,
) -> NetIncome:
    rules = regulatory()
    size, area = household.unit_size, household.area

    # (B) 20 percent of gross earned income.
    earned_deduction = round_half_up_to_dollar(
        Exact.percent(earned, rules.earned_income_deduction_percent)
    )
    explanation.add(
        "SNAP.EARNED_DED",
        -earned_deduction,
        rounding="ROUND.INCOME_WHOLE_DOLLAR",
        param="regulatory.earned_income_deduction_percent",
    )

    # (C) Standard deduction for the household size and area.
    standard = params.standard_deduction(area, size)
    explanation.add("SNAP.STD_DED", -standard.cents, param=standard.path)

    # (D) Medical costs over the threshold, for elderly or disabled members only.
    medical = 0
    if household.has_elderly_or_disabled():
        over = household.medical_expenses_cents - rules.medical_deduction_threshold_cents
        medical = round_half_up_to_dollar(max(0, over))
    if medical or household.medical_expenses_cents:
        note = None if household.has_elderly_or_disabled() else "no elderly or disabled member"
        explanation.add(
            "SNAP.MEDICAL_DED",
            -medical,
            rounding="ROUND.INCOME_WHOLE_DOLLAR",
            param="regulatory.medical_deduction_threshold_cents",
            note=note,
        )

    # (E) Dependent care.
    dependent_care = round_half_up_to_dollar(household.dependent_care_cents)
    if dependent_care:
        explanation.add(
            "SNAP.DEPENDENT_CARE_DED", -dependent_care, rounding="ROUND.INCOME_WHOLE_DOLLAR"
        )

    # (F) Legally obligated child support, where the State treats it as a deduction.
    child_support = 0
    if options.child_support == "deduction":
        child_support = round_half_up_to_dollar(household.child_support_paid_cents)
        if child_support:
            explanation.add(
                "SNAP.CHILD_SUPPORT_DED", -child_support, rounding="ROUND.INCOME_WHOLE_DOLLAR"
            )

    # (G) Homeless shelter deduction.
    homeless = 0
    if household.homeless_shelter_deduction:
        lookup = params.area_amount("homeless_shelter_deduction", area)
        homeless = lookup.cents
        explanation.add("SNAP.HOMELESS_DED", -homeless, param=lookup.path)

    before_shelter = gross - earned_deduction - standard.cents - medical - dependent_care
    before_shelter -= child_support + homeless
    adjusted = round_half_up_to_dollar(max(0, before_shelter))
    explanation.add("SNAP.ADJUSTED_INCOME", adjusted, rounding="ROUND.INCOME_WHOLE_DOLLAR")

    # (H) and (I) Excess shelter: costs over half of the adjusted income, capped unless an
    # elderly or disabled member is present. None with the homeless shelter deduction.
    shelter_deduction = 0
    if not household.homeless_shelter_deduction:
        costs = household.shelter_costs_cents
        if costs:
            explanation.add("SNAP.SHELTER_COSTS", costs)
            # The excess shelter deduction is one calculation, rounded once (7 CFR
            # 273.10(e)(1)(ii)(A)): costs minus the exact half of income, then whole dollars.
            # Rounding the half first can take up to $1 from the household (T-012, found by E1).
            half = Exact.percent(adjusted, rules.shelter_income_share_percent)
            excess_exact = subtract(Exact(costs), half)
            excess = round_half_up_to_dollar(excess_exact) if excess_exact.numerator > 0 else 0
            half_cents = half.numerator // half.denominator  # exact: income is whole dollars
            cap = params.area_amount("excess_shelter_cap", area)
            uncapped = household.has_elderly_or_disabled()
            capped = not uncapped and excess > cap.cents
            shelter_deduction = cap.cents if capped else excess
            if capped:
                outcome = "capped"
            elif uncapped:
                outcome = "no cap (elderly or disabled member)"
            else:
                outcome = "under the cap"
            explanation.add(
                "SNAP.SHELTER_DED",
                -shelter_deduction,
                rounding="ROUND.INCOME_WHOLE_DOLLAR",
                param=cap.path if capped else "regulatory.shelter_income_share_percent",
                note=f"costs {costs} - half of income {half_cents} = {excess} cents; {outcome}",
            )

    net = round_half_up_to_dollar(max(0, adjusted - shelter_deduction))
    explanation.add("SNAP.NET_INCOME", net, rounding="ROUND.INCOME_WHOLE_DOLLAR")
    return NetIncome(adjusted, shelter_deduction, net)
