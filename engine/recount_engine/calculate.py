"""calculate(): one household, one month, one fiscal year, with a cited explanation."""

from __future__ import annotations

from recount_engine.allotment import allotment
from recount_engine.deductions import net_income
from recount_engine.eligibility import Findings, asset_test, gross_test, net_test
from recount_engine.explain import Explanation
from recount_engine.household import Household, Options
from recount_engine.income import gross_income
from recount_engine.params import MissingParameters, load
from recount_engine.result import Line, Result, Status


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


def _calculate_one(household: Household, options: Options) -> Result:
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


OPTION_LINE = "SNAP.HOMELESS_ACTUAL_COSTS_OPTION"


def _paid(result: Result) -> int:
    if result.status != Status.ELIGIBLE:
        return 0  # an ineligible or unsettled result pays nothing
    return result.allotment_cents or 0


def _actual_costs_pay_more(actual: Result, homeless: Result) -> bool:
    """Actual costs give the household a higher allotment than the homeless deduction.

    Only a settled, eligible actual-cost result counts. The shelter choice changes only net
    income, and a lower net income never lowers the allotment or fails a test that a higher one
    passes, so when the homeless result is not settled (net test with categorical eligibility
    unknown) the actual-cost amount is at least anything the homeless option could pay.
    """
    return actual.status == Status.ELIGIBLE and _paid(actual) > _paid(homeless)


def _amount(result: Result, line_id: str) -> int:
    return -next((line.amount_cents for line in result.lines if line.id == line_id), 0)


def _outcome(result: Result) -> str:
    if result.status == Status.ELIGIBLE:
        return f"allotment {result.allotment_cents} cents"
    return "ineligible" if result.status == Status.INELIGIBLE else "not settled"


def _with_option_line(result: Result, after: str, line: Line, **update: object) -> Result:
    lines = list(result.lines)
    at = next(i for i, x in enumerate(lines) if x.id == after) + 1
    return result.model_copy(update={"lines": [*lines[:at], line, *lines[at:]], **update})


def calculate(household: Household, options: Options | None = None) -> Result:
    """One household, one month. For a homeless household with shelter costs, 7 CFR
    273.9(d)(6)(i) lets it "claim actual costs ... instead of the homeless shelter deduction if
    actual costs are higher and verified": both are computed, actual costs are used only when
    verified and higher (a tie keeps the homeless deduction), and an unverified higher amount is
    reported, never paid."""
    options = options or Options()
    homeless = _calculate_one(household, options)
    if not (household.homeless_shelter_deduction and household.shelter_costs_cents > 0):
        return homeless
    actual = _calculate_one(
        household.model_copy(update={"homeless_shelter_deduction": False}), options
    )
    if not any(line.id == "SNAP.NET_INCOME" for line in homeless.lines):
        return homeless  # stopped before any arithmetic; the same holds for actual costs
    higher = _actual_costs_pay_more(actual, homeless)
    verified = household.shelter_costs_verified is True
    if not verified and not higher:
        return homeless
    actual_text = (
        f"actual costs (excess shelter deduction {_amount(actual, 'SNAP.SHELTER_DED')} cents): "
        f"{_outcome(actual)}"
    )
    homeless_text = (
        f"homeless shelter deduction ({_amount(homeless, 'SNAP.HOMELESS_DED')} cents): "
        f"{_outcome(homeless)}"
    )
    if verified and higher:
        note = f"shelter costs verified; {actual_text}; {homeless_text}; actual costs used"
    elif verified:
        note = (
            f"shelter costs verified; {actual_text}; {homeless_text}; homeless shelter deduction "
            "kept: actual costs do not give a higher allotment"
        )
    else:
        note = (
            f"shelter costs not verified; {actual_text} if verified; {homeless_text}; homeless "
            "shelter deduction kept until the costs are verified"
        )
    explanation = Explanation()
    explanation.add(OPTION_LINE, 0, note=note)  # a test line: both amounts are in the note
    line = explanation.lines[0]
    if verified and higher:
        return _with_option_line(actual, "SNAP.SHELTER_DED", line)
    if verified:
        return _with_option_line(homeless, "SNAP.HOMELESS_DED", line)
    return _with_option_line(
        homeless, "SNAP.HOMELESS_DED", line, if_costs_verified_allotment_cents=_paid(actual)
    )
