# The formula (regular-rules units)

SPEC section 4.1, as implemented in `engine/recount_engine/`. Each step names the engine's rule ID (`engine/recount_engine/rules.py`) and the registry excerpt it cites (`regs/registry.yaml`, verbatim eCFR text). Amounts are in [fy-tables.md](fy-tables.md); rounding is in [rounding.md](rounding.md).

All money is integer cents for one household, one month, one fiscal year.

## 0. Preconditions

Before any arithmetic the engine checks whether the federal formula alone can settle the unit (MFIP, SSI-CAP, State utility allowance, State TANF rounding, child support option, initial month, missing fiscal year). Any of these returns INCONCLUSIVE with the reason. See [decision-tree.md](decision-tree.md).

## 1. Asset test

- Categorically eligible (`categorically_eligible: true`): no asset test. `SNAP.CATEGORICAL_ASSETS`, REG-273.8-a.
- Otherwise countable resources must be at most the asset limit, the higher limit when a member is elderly or disabled. `SNAP.ASSET_TEST`, REG-273.8-b. Parameter `asset_limits`.
- Assets unknown, or above the limit with categorical eligibility unknown: INCONCLUSIVE. Never assume a unit passes.

## 2. Gross income

Gross = earned + unearned, each rounded to whole dollars. `SNAP.GROSS_INCOME`, REG-273.10-e-1-i-A (definitions: REG-273.9-b-1 earned, REG-273.9-b-2 unearned).

## 3. Gross income test (130% of poverty)

- Categorically eligible: no gross or net test. `SNAP.CATEGORICAL_INCOME`, REG-273.9-a.
- Elderly or disabled member: no gross test, net test only. `SNAP.GROSS_TEST_EXEMPT`, REG-273.9-a and REG-273.10-e-2-i-A.
- Otherwise gross must be at most the 130% limit for the unit size and area. `SNAP.GROSS_TEST`, REG-273.9-a-1-i (Alaska REG-273.9-a-1-ii, Hawaii REG-273.9-a-1-iii), REG-273.10-e-2-i-B. Parameter `income_limits.gross_130_percent`.
- Above the limit with categorical eligibility (including the State's broad-based categorical eligibility) unknown: INCONCLUSIVE.

## 4. Deductions, in the order of 7 CFR 273.10(e)(1)(i)

| Order | Deduction | Engine rule | Registry | Amount |
|---|---|---|---|---|
| (B) | 20% of gross earned income | `SNAP.EARNED_DED` | REG-273.9-d-2, REG-273.10-e-1-i-B | `regulatory.earned_income_deduction_percent` |
| (C) | Standard deduction by unit size and area | `SNAP.STD_DED` | REG-273.9-d-1, REG-273.10-e-1-i-C | `standard_deduction` |
| (D) | Medical costs over $35, elderly or disabled members only | `SNAP.MEDICAL_DED` | REG-273.9-d-3, REG-273.10-e-1-i-D | `regulatory.medical_deduction_threshold_cents` |
| (E) | Dependent care | `SNAP.DEPENDENT_CARE_DED` | REG-273.9-d-4, REG-273.10-e-1-i-E | actual cost |
| (F) | Legally obligated child support (State option: deduction) | `SNAP.CHILD_SUPPORT_DED` | REG-273.9-d-5, REG-273.10-e-1-i-F | actual paid |
| (G) | Homeless shelter deduction | `SNAP.HOMELESS_DED` | REG-273.9-d-6-i, REG-273.10-e-1-i-G | `homeless_shelter_deduction` |

Income after these deductions, floored at 0 and rounded to whole dollars: `SNAP.ADJUSTED_INCOME`, REG-273.10-e-1-i-H.

## 5. Excess shelter deduction

- Shelter costs (`SNAP.SHELTER_COSTS`, REG-273.10-e-1-i-H) above 50% of the adjusted income. `SNAP.SHELTER_DED`, REG-273.9-d-6-ii, REG-273.10-e-1-i-I. Parameter `regulatory.shelter_income_share_percent`.
- Capped at `excess_shelter_cap` unless the unit has an elderly or disabled member.
- Computed as one calculation and rounded once (costs minus the exact half of income); see [rounding.md](rounding.md).
- A unit taking the homeless shelter deduction gets no excess shelter deduction.
- A homeless unit that reports shelter costs is computed both ways: actual costs replace the homeless shelter deduction only when the costs are verified and give a higher allotment (a tie keeps the homeless deduction); an unverified higher amount is reported as `if_costs_verified_allotment_cents`, never paid. `SNAP.HOMELESS_ACTUAL_COSTS_OPTION`, REG-273.9-d-6-i.

## 6. Net income and the net test (100% of poverty)

- Net = adjusted income − excess shelter deduction, floored at 0, whole dollars. `SNAP.NET_INCOME`, REG-273.10-e-1-i-I.
- Net must be at most the 100% limit (every non-categorical unit, elderly or disabled included). `SNAP.NET_TEST`, REG-273.9-a-2-i (Alaska REG-273.9-a-2-ii, Hawaii REG-273.9-a-2-iii). Parameter `income_limits.net_100_percent`.
- Above the limit with categorical eligibility unknown: INCONCLUSIVE.

## 7. Allotment

- Start from the maximum allotment for the unit size and area. `SNAP.MAX_ALLOTMENT`, REG-273.10-e-4-ii. Parameter `max_allotment`. FY2027 caps units of 18 or more at `size_18_and_over`; FY2024 prints no cap.
- Subtract 30% of net income. `SNAP.NET_30PCT`, REG-273.10-e-2-ii-A. Parameter `regulatory.net_income_contribution_percent`. Rounding is a State option: REG-273.10-e-2-ii-A-1 or REG-273.10-e-2-ii-A-2.
- Floor at 0. `SNAP.ALLOTMENT_FLOOR`, REG-273.10-e-2-iii.
- Units of 1 or 2 people get at least the minimum benefit (a table value, not 8% of the rounded maximum). `SNAP.MINIMUM_BENEFIT`, REG-273.10-e-2-ii-C. Parameter `minimum_benefit`.

## 8. Explanation

Every step above adds a line `{id, label, amount_cents, rule, excerpt_id, param, rounding}` (SPEC 4.4). An explanation may cite only `excerpt_id`s present in `regs/registry.yaml`; `make verify` and the engine tests enforce this.
