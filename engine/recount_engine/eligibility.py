"""The asset, gross income and net income tests: 7 CFR 273.8 and 273.9(a)."""

from __future__ import annotations

from dataclasses import dataclass, field

from recount_engine.explain import Explanation
from recount_engine.household import Household
from recount_engine.money import Cents
from recount_engine.params import Params


@dataclass
class Findings:
    inconclusive: list[str] = field(default_factory=list)
    ineligible: list[str] = field(default_factory=list)


def asset_test(
    household: Household, params: Params, explanation: Explanation, findings: Findings
) -> None:
    if household.categorically_eligible is True:
        explanation.add("SNAP.CATEGORICAL_ASSETS", 0)
        return
    limit = params.asset_limit(household.has_elderly_or_disabled())
    if household.assets_cents is None:
        findings.inconclusive.append(
            "assets unknown: the asset test (7 CFR 273.8(b)) cannot be applied and categorical "
            "eligibility is not established"
        )
        return
    passed = household.assets_cents <= limit.cents
    explanation.add(
        "SNAP.ASSET_TEST",
        limit.cents,
        param=limit.path,
        note=f"assets {household.assets_cents} {'<=' if passed else '>'} limit {limit.cents} cents",
    )
    if passed:
        return
    if household.categorically_eligible is None:
        findings.inconclusive.append(
            "assets are above the limit and categorical eligibility, which removes the asset "
            "test (7 CFR 273.8(a)), is unknown"
        )
    else:
        findings.ineligible.append("assets above the limit (7 CFR 273.8(b))")


def gross_test(
    household: Household,
    params: Params,
    gross: Cents,
    explanation: Explanation,
    findings: Findings,
) -> None:
    if household.categorically_eligible is True:
        explanation.add("SNAP.CATEGORICAL_INCOME", 0)
        return
    if household.has_elderly_or_disabled():
        explanation.add("SNAP.GROSS_TEST_EXEMPT", 0)
        return
    limit = params.income_limit("gross", household.area, household.unit_size)
    passed = gross <= limit.cents
    explanation.add(
        "SNAP.GROSS_TEST",
        limit.cents,
        param=limit.path,
        note=f"gross {gross} {'<=' if passed else '>'} limit {limit.cents} cents",
    )
    if passed:
        return
    if household.categorically_eligible is None:
        findings.inconclusive.append(
            "gross income is above the 130% limit and categorical eligibility (including the "
            "State's broad-based categorical eligibility) is unknown"
        )
    else:
        findings.ineligible.append("gross income above the 130% limit (7 CFR 273.9(a)(1))")


def net_test(
    household: Household,
    params: Params,
    net: Cents,
    explanation: Explanation,
    findings: Findings,
) -> None:
    if household.categorically_eligible is True:
        return  # the CATEGORICAL_INCOME line already covers the net test
    limit = params.income_limit("net", household.area, household.unit_size)
    passed = net <= limit.cents
    explanation.add(
        "SNAP.NET_TEST",
        limit.cents,
        param=limit.path,
        note=f"net {net} {'<=' if passed else '>'} limit {limit.cents} cents",
    )
    if passed:
        return
    if household.categorically_eligible is None:
        findings.inconclusive.append(
            "net income is above the 100% limit and categorical eligibility is unknown"
        )
    else:
        findings.ineligible.append("net income above the 100% limit (7 CFR 273.9(a)(2))")
