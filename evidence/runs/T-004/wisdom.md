# T-004 investigation (Codebase Wisdom)

Ticket: https://github.com/Prashant-thakur77/recount/issues/7
Tools: Qodo CLI 2.9.1 read tools (`codebase list-prs`, `codebase grep`, `codebase get-pr`, `pull-request stats`, `cross-repo relations`) plus the PR review sessions read with Review Resolver.

## What the tools could see

- `pull-request stats` returned `MT-NOT-FOUND`: no merged pull requests yet, so there is no indexed history of an earlier engine change to follow.
- `cross-repo relations` returned no relations: Recount has no coupled repositories.
- `codebase list-prs` showed three open PRs stacked in order: #3 (T-001) → #4 (T-002) → #6 (T-003). The engine branch sits on top of #6.
- `codebase grep` on `t/5-fy2027-params` at `5f889ec` confirmed the parameter file layout the engine reads (`engine/params/fy2027.json`): every income table keyed by `contiguous`, `guam`, `virgin_islands`, `alaska`, `hawaii` with `printed_column`; allotment tables keyed by the seven allotment areas.

## Reuse

| Existing piece | Where | How the engine uses it |
|---|---|---|
| Regulation registry | `regs/registry.yaml` (49 entries, PR #4) | Every explanation line carries an `excerpt_id` from it, with the verbatim text attached. A test enumerates every line the engine can emit and checks the ID exists. |
| FY2027 parameters | `engine/params/fy2027.json` (PR #6) | Read by fiscal year. No amount is written into engine code. |
| Parameter validation | `tools/params/validate.py` (PR #6) | Stays the CI gate for parameter files. The engine reads the already-validated file and refuses a year it has no file for. |
| Area mapping | allotment areas `alaska_urban`, `alaska_rural_1`, `alaska_rural_2` vs deduction/income area `alaska` | The engine maps each allotment area to its income and deduction area. |

## Rules the regulation text leaves to states (from the registry)

- Income rounding: 273.10(e)(1)(ii)(A) whole dollars, or (B) the state's TANF procedure. (A) is fully specified, so the engine implements it; (B) depends on each state and returns INCONCLUSIVE.
- 30% of net income: 273.10(e)(2)(ii)(A)(1) round up, or (A)(2) do not round and round the allotment down. Both are implemented and named on the line.
- Child support: 273.9(d)(5) deduction or exclusion at state option; unknown means INCONCLUSIVE.

## What earlier reviews in this repo flagged that the engine must avoid

- The minimum benefit must come from the table, not from 8% of the rounded maximum (PR #6, `test_minimum_benefit_is_a_table_value_not_a_formula`).
- Floats in money values (PR #6 review: "Decimal money values pass schema validation"). The engine uses integer cents and exact rational arithmetic for percentages.
- Silent fallbacks: the PR #3 and #4 reviews repeatedly flagged cases where malformed input passed quietly. The engine reports INCONCLUSIVE with a reason instead of guessing.

## Affected

- `pyproject.toml` (workspace member for the engine package, pytest and mypy paths).
- Nothing in `reference/` (rule 4: never change both engines in one PR).

## Alternatives considered

- Floating-point or `Decimal` arithmetic: rejected; integer cents with exact integer rounding functions keep every step exact and testable.
- Computing the minimum benefit and income limits from formulas: rejected; the memo's tables are the source of truth.
- One status for "eligible with $0" and "ineligible": rejected; 273.10(e)(2)(iii) treats an eligible household of three or more with no benefit differently from an ineligible one, so the engine returns ELIGIBLE with 0.
