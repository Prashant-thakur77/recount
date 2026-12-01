"""calculate(): one household, one month, one fiscal year, with a cited explanation."""

from __future__ import annotations

from recount_engine.allotment import allotment
from recount_engine.deductions import net_income
from recount_engine.eligibility import Findings, asset_test, gross_test, net_test
from recount_engine.explain import Explanation
from recount_engine.household import Household, Options
from recount_engine.income import gross_income
from recount_engine.params import MissingParameters, load
from recount_engine.result import Result, Status


def _preconditions(household: Household, options: Options) -> list[str]:
    """Reasons the federal formula alone cannot settle this unit. Never guessed around."""
    reasons = []
    if household.program == "mfip":
        reasons.append("Minnesota Family Investment Program units use a separate State formula")
    if household.program == "ssi_cap":
        reasons.append("SSI Combined Application Project units use State standard benefits")
    if household.utilities == "state_sua":
        reasons.append("the State standard utility allowance amount is not modelled")
    if options.income_rounding == "state_tanf_procedure":
        reasons.append(
            "income rounding follows the State's TANF procedure (7 CFR 273.10(e)(1)(ii)(B)), "
            "which differs by State"
        )
    if household.child_support_paid_cents and options.child_support is None:
        reasons.append(
            "child support paid: the State chooses a deduction or an exclusion (7 CFR 273.9(d)(5))"
        )
    if household.child_support_paid_cents and options.child_support == "exclusion":
        reasons.append("the child support exclusion is not modelled")
    if household.initial_month:
        reasons.append("initial months are prorated (7 CFR 273.10(a)(1)), which is not modelled")
    return reasons


def calculate(household: Household, options: Options | None = None) -> Result:
    options = options or Options()
    option_values: dict[str, str | None] = dict(options.model_dump())

    def result(
        status: Status, amount: int | None, lines: Explanation, findings: Findings
    ) -> Result:
        return Result(
            fiscal_year=household.fiscal_year,
            unit_size=household.unit_size,
            area=household.area,
            status=status,
            allotment_cents=amount,
            lines=lines.lines,
            inconclusive_reasons=findings.inconclusive,
            ineligible_reasons=findings.ineligible,
            options=option_values,
        )

    explanation = Explanation()
    findings = Findings(inconclusive=_preconditions(household, options))
    try:
        params = load(household.fiscal_year)
    except MissingParameters as exc:
        findings.inconclusive.append(str(exc))
    if findings.inconclusive:
        return result(Status.INCONCLUSIVE, None, explanation, findings)

    asset_test(household, params, explanation, findings)
    gross, earned = gross_income(household, explanation)
    gross_test(household, params, gross, explanation, findings)
    computed = net_income(household, options, params, gross, earned, explanation)
    net_test(household, params, computed.net_income, explanation, findings)

    # A definite failure settles the case even when something else is unknown: an unknown
    # cannot make an ineligible household eligible. Unknowns stay listed for the reader.
    if findings.ineligible:
        return result(Status.INELIGIBLE, 0, explanation, findings)
    if findings.inconclusive:
        return result(Status.INCONCLUSIVE, None, explanation, findings)
    amount = allotment(household, options, params, computed.net_income, explanation)
    return result(Status.ELIGIBLE, amount, explanation, findings)
