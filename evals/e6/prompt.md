# E6 prompt template

This file is the exact prompt E6 sends, one call per sampled unit. `evals/e6_llm_baseline.py` reads the two `text` blocks below: the first is the system prompt, the second is the user message, whose `{placeholders}` are filled from the same household facts the engine receives for that unit. Nothing else is sent: no tools, no parameter tables, no USDA `FSBEN` value and no engine answer. The SHA-256 of this whole file is recorded in `evals/results/e6.json`.

How the facts are written: money is monthly, in dollars and cents; "not recorded" means the QC record leaves the field blank, which the engine also treats as unknown. The State choices listed in the message are the ones the engine applies to every E1 unit (`Options` defaults, child support as a deduction).

## System prompt

```text
You are an expert on the Supplemental Nutrition Assistance Program (SNAP) benefit rules in 7 CFR Part 273 and the USDA cost-of-living adjustments. Work out answers yourself from the rules and the figures you know. You have no tools.
```

## User message

```text
Compute this household's monthly SNAP allotment.

Program year and place: federal fiscal year 2024 (October 1, 2023 to September 30, 2024), in the 48 contiguous States and the District of Columbia. Use the FY2024 maximum allotments, standard deductions, excess shelter deduction cap, homeless shelter deduction, income limits, asset limits and minimum benefit.

Household facts (monthly amounts):
- People in the SNAP unit: {unit_size}
- Members who are elderly (60 or older) or disabled: {elderly_or_disabled}
- Gross earned income: {earned}
- Gross unearned income: {unearned}
- Dependent care costs paid: {dependent_care}
- Legally obligated child support paid: {child_support}
- Out-of-pocket medical expenses of the elderly or disabled members (total, before any $35 threshold): {medical}
- Shelter costs (rent or mortgage, property taxes, insurance and actual utility costs): {shelter}
- Homeless household that gets the homeless shelter deduction: {homeless}
- Countable resources (assets): {assets}
- Categorically eligible (TANF, SSI or the State's broad-based categorical eligibility): {categorical}

State choices that apply:
- Income and deductions are rounded to whole dollars: 49 cents or less round down, 50 cents or more round up.
- 30 percent of net income is rounded up to the next whole dollar.
- Child support paid is a deduction from income, not an exclusion.
- Utilities are the actual costs above; there is no standard utility allowance.
- This is an ongoing full month, not a prorated first month.

Show brief working: each step with its amount. If the household is not eligible, or the benefit works out to nothing, the allotment is $0.00.

End your reply with exactly one final line in this form and nothing after it:
ALLOTMENT: $<dollars>.<cents>
For example: ALLOTMENT: $123.45
```
