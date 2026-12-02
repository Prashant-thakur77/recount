"""Every explanation line the engine can emit, with the regulation it rests on.

The test suite checks that every `excerpt_id` here exists in regs/registry.yaml, so the engine
cannot cite a source that is not in the curated registry.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

Kind = Literal["income", "deduction", "subtotal", "test", "benefit"]


@dataclass(frozen=True)
class Rule:
    id: str
    label: str
    kind: Kind
    citation: str
    excerpt_id: str


_RULES = (
    Rule("SNAP.ASSET_TEST", "Asset test", "test", "7 CFR 273.8(b)", "REG-273.8-b"),
    Rule(
        "SNAP.CATEGORICAL_ASSETS",
        "Categorically eligible: no asset test",
        "test",
        "7 CFR 273.8(a)",
        "REG-273.8-a",
    ),
    Rule(
        "SNAP.CATEGORICAL_INCOME",
        "Categorically eligible: no gross or net income test",
        "test",
        "7 CFR 273.9(a)",
        "REG-273.9-a",
    ),
    Rule(
        "SNAP.GROSS_TEST_EXEMPT",
        "Elderly or disabled member: no gross income test",
        "test",
        "7 CFR 273.9(a)",
        "REG-273.9-a",
    ),
    Rule(
        "SNAP.GROSS_INCOME",
        "Gross monthly income",
        "income",
        "7 CFR 273.10(e)(1)(i)(A)",
        "REG-273.10-e-1-i-A",
    ),
    Rule(
        "SNAP.GROSS_TEST",
        "Gross income test (130% of poverty)",
        "test",
        "7 CFR 273.9(a)(1)(i)",
        "REG-273.9-a-1-i",
    ),
    Rule(
        "SNAP.EARNED_DED",
        "Earned income deduction (20%)",
        "deduction",
        "7 CFR 273.9(d)(2)",
        "REG-273.9-d-2",
    ),
    Rule("SNAP.STD_DED", "Standard deduction", "deduction", "7 CFR 273.9(d)(1)", "REG-273.9-d-1"),
    Rule(
        "SNAP.MEDICAL_DED",
        "Excess medical deduction (over $35)",
        "deduction",
        "7 CFR 273.9(d)(3)",
        "REG-273.9-d-3",
    ),
    Rule(
        "SNAP.DEPENDENT_CARE_DED",
        "Dependent care deduction",
        "deduction",
        "7 CFR 273.9(d)(4)",
        "REG-273.9-d-4",
    ),
    Rule(
        "SNAP.CHILD_SUPPORT_DED",
        "Child support deduction",
        "deduction",
        "7 CFR 273.9(d)(5)",
        "REG-273.9-d-5",
    ),
    Rule(
        "SNAP.HOMELESS_DED",
        "Homeless shelter deduction",
        "deduction",
        "7 CFR 273.9(d)(6)(i)",
        "REG-273.9-d-6-i",
    ),
    Rule(
        "SNAP.HOMELESS_ACTUAL_COSTS_OPTION",
        "Homeless household: actual shelter costs or the homeless shelter deduction",
        "test",
        "7 CFR 273.9(d)(6)(i)",
        "REG-273.9-d-6-i",
    ),
    Rule(
        "SNAP.ADJUSTED_INCOME",
        "Income after deductions, before shelter",
        "subtotal",
        "7 CFR 273.10(e)(1)(i)(H)",
        "REG-273.10-e-1-i-H",
    ),
    Rule(
        "SNAP.SHELTER_COSTS",
        "Shelter costs",
        "subtotal",
        "7 CFR 273.10(e)(1)(i)(H)",
        "REG-273.10-e-1-i-H",
    ),
    Rule(
        "SNAP.SHELTER_DED",
        "Excess shelter deduction",
        "deduction",
        "7 CFR 273.9(d)(6)(ii)",
        "REG-273.9-d-6-ii",
    ),
    Rule(
        "SNAP.NET_INCOME",
        "Net monthly income",
        "subtotal",
        "7 CFR 273.10(e)(1)(i)(I)",
        "REG-273.10-e-1-i-I",
    ),
    Rule(
        "SNAP.NET_TEST",
        "Net income test (100% of poverty)",
        "test",
        "7 CFR 273.9(a)(2)(i)",
        "REG-273.9-a-2-i",
    ),
    Rule(
        "SNAP.MAX_ALLOTMENT",
        "Maximum allotment for the household size",
        "benefit",
        "7 CFR 273.10(e)(4)(ii)",
        "REG-273.10-e-4-ii",
    ),
    Rule(
        "SNAP.NET_30PCT",
        "30% of net income",
        "benefit",
        "7 CFR 273.10(e)(2)(ii)(A)",
        "REG-273.10-e-2-ii-A",
    ),
    Rule(
        "SNAP.ALLOTMENT_FLOOR",
        "No benefit below zero",
        "benefit",
        "7 CFR 273.10(e)(2)(iii)",
        "REG-273.10-e-2-iii",
    ),
    Rule(
        "SNAP.MINIMUM_BENEFIT",
        "Minimum benefit top-up (1 and 2 person units)",
        "benefit",
        "7 CFR 273.10(e)(2)(ii)(C)",
        "REG-273.10-e-2-ii-C",
    ),
)

ROUNDING_RULES = (
    Rule(
        "ROUND.INCOME_WHOLE_DOLLAR",
        "Income rounded to whole dollars",
        "subtotal",
        "7 CFR 273.10(e)(1)(ii)(A)",
        "REG-273.10-e-1-ii-A",
    ),
    Rule(
        "ROUND.NET_30PCT_UP",
        "30% of net income rounded up to the dollar",
        "subtotal",
        "7 CFR 273.10(e)(2)(ii)(A)(1)",
        "REG-273.10-e-2-ii-A-1",
    ),
    Rule(
        "ROUND.ALLOTMENT_DOWN",
        "Allotment rounded down to the dollar",
        "subtotal",
        "7 CFR 273.10(e)(2)(ii)(A)(2)",
        "REG-273.10-e-2-ii-A-2",
    ),
)

RULES: dict[str, Rule] = {rule.id: rule for rule in (*_RULES, *ROUNDING_RULES)}
