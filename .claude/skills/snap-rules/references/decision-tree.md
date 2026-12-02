# Decision tree: unit type to applicable rules

How the engine (`engine/recount_engine/calculate.py`, `eligibility.py`, `deductions.py`, `allotment.py`) decides which rules apply to a unit and when it returns INCONCLUSIVE. Rule IDs are in [formula.md](formula.md); amounts in [fy-tables.md](fy-tables.md).

The reasons in quotes are the exact strings the engine puts in `inconclusive_reasons`; a test runs the engine on each case and checks it still says this.

## 1. Can the federal formula settle this unit at all?

Checked first, in this order, before any arithmetic (`_preconditions` in `calculate.py`). Every reason found is listed; any one makes the result INCONCLUSIVE with no allotment.

| Unit | Result | Reason given |
|---|---|---|
| `program: mfip` (Minnesota) | INCONCLUSIVE | "Minnesota Family Investment Program units use a separate State formula" |
| `program: ssi_cap` | INCONCLUSIVE | "SSI Combined Application Project units use State standard benefits" |
| `utilities: state_sua` | INCONCLUSIVE | "the State standard utility allowance amount is not modelled" |
| Option `income_rounding: state_tanf_procedure` | INCONCLUSIVE | "income rounding follows the State's TANF procedure (7 CFR 273.10(e)(1)(ii)(B)), which differs by State" |
| Child support paid, `child_support` option not given | INCONCLUSIVE | "child support paid: the State chooses a deduction or an exclusion (7 CFR 273.9(d)(5))" |
| Child support paid, option `exclusion` | INCONCLUSIVE | "the child support exclusion is not modelled" |
| `initial_month: true` | INCONCLUSIVE | "initial months are prorated (7 CFR 273.10(a)(1)), which is not modelled" |
| No `engine/params/fy<YEAR>.json` for `fiscal_year` | INCONCLUSIVE | "no parameter file for fiscal year <YEAR>: fy<YEAR>.json" |

Otherwise the unit is a regular-rules unit: continue.

## 2. Area

`area` picks the tables: `contiguous` (48 States and DC), `alaska_urban`, `alaska_rural_1`, `alaska_rural_2`, `hawaii`, `guam`, `virgin_islands`. Maximum and minimum allotments use the allotment area; income limits, the standard deduction, the shelter cap and the homeless deduction use the income area (the three Alaska areas share `alaska`; Guam and the Virgin Islands share the 48-State income limits but have their own deductions).

## 3. Eligibility tests

```
categorically_eligible?
├─ true  → SNAP.CATEGORICAL_ASSETS and SNAP.CATEGORICAL_INCOME: no asset, gross or net test
├─ false → each failed test is INELIGIBLE (allotment 0)
└─ null (unknown) → a failed test is INCONCLUSIVE (categorical eligibility could remove it)

asset test (unless categorically eligible)
├─ assets_cents null → INCONCLUSIVE
├─ assets ≤ limit (higher limit with an elderly or disabled member) → pass
└─ assets > limit → INELIGIBLE, or INCONCLUSIVE when categorical eligibility is unknown

gross test (unless categorically eligible)
├─ elderly or disabled member → SNAP.GROSS_TEST_EXEMPT (net test only)
└─ gross ≤ 130% limit → pass; else INELIGIBLE, or INCONCLUSIVE when categorical eligibility is unknown

net test (unless categorically eligible; elderly or disabled units included)
└─ net ≤ 100% limit → pass; else INELIGIBLE, or INCONCLUSIVE when categorical eligibility is unknown
```

Reasons the tests give:

| Case | Result | Reason given |
|---|---|---|
| Assets not supplied, not categorically eligible | INCONCLUSIVE | "assets unknown: the asset test (7 CFR 273.8(b)) cannot be applied and categorical eligibility is not established" |
| Assets above the limit, categorical eligibility unknown | INCONCLUSIVE | "assets are above the limit and categorical eligibility, which removes the asset test (7 CFR 273.8(a)), is unknown" |
| Gross above 130%, categorical eligibility unknown | INCONCLUSIVE | "gross income is above the 130% limit and categorical eligibility (including the State's broad-based categorical eligibility) is unknown" |
| Net above 100%, categorical eligibility unknown | INCONCLUSIVE | "net income is above the 100% limit and categorical eligibility is unknown" |

A definite failure wins over an unknown: when any test is INELIGIBLE the result is INELIGIBLE (allotment 0) even if something else is unknown, because an unknown cannot make an ineligible unit eligible. The unknowns stay listed.

## 4. Deductions by unit type

| Unit has | Applies | Does not apply |
|---|---|---|
| Earned income | `SNAP.EARNED_DED` (20%) | |
| Every unit | `SNAP.STD_DED` (by size; the size-6 amount for larger units) | |
| Elderly or disabled member with medical costs | `SNAP.MEDICAL_DED` (over $35) | Medical costs of a unit without such a member (shown as 0 with a note) |
| Dependent care costs | `SNAP.DEPENDENT_CARE_DED` | |
| Child support paid, option `deduction` | `SNAP.CHILD_SUPPORT_DED` | |
| `homeless_shelter_deduction: true` | `SNAP.HOMELESS_DED` | `SNAP.SHELTER_DED` (no excess shelter deduction) |
| Shelter costs, not homeless | `SNAP.SHELTER_DED`, capped | |
| Shelter costs, elderly or disabled member | `SNAP.SHELTER_DED`, **no cap** | |

## 5. Benefit by unit size

| Unit size | Rules |
|---|---|
| 1 or 2 | `SNAP.MAX_ALLOTMENT`, `SNAP.NET_30PCT`, `SNAP.ALLOTMENT_FLOOR` if negative, then `SNAP.MINIMUM_BENEFIT` top-up to the table minimum |
| 3 to 17 | `SNAP.MAX_ALLOTMENT` (table, plus each additional member above 8), `SNAP.NET_30PCT`, `SNAP.ALLOTMENT_FLOOR`: an eligible unit can get $0 |
| 18 or more | As above; FY2027 uses `size_18_and_over` (the cap), FY2024 keeps adding the per-member amount (no cap printed) |

The 30% rounding follows the `net_30pct_rounding` option (see [rounding.md](rounding.md)).
