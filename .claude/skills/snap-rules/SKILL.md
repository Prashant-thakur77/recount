---
name: snap-rules
description: Domain reference for the SNAP benefit formula as Recount implements it. Read it before changing or reviewing engine/, reference/, engine/params/ or data/golden/, before triaging an appeal, and when explaining an allotment. Holds the formula with registry citations, the FY2027 and FY2024 tables generated from the parameter files, the named rounding rules and a decision tree from unit type to applicable rules and INCONCLUSIVE cases.
---

# SNAP rules (reference)

What the engine computes, in what order, from which regulation and which table. Read the file you need; each is short.

| File | Read it when |
|---|---|
| [references/formula.md](references/formula.md) | You need the order of the calculation and the regulation each step rests on (registry IDs from `regs/registry.yaml`). |
| [references/fy-tables.md](references/fy-tables.md) | You need an amount for a fiscal year: income limits, maximum allotments, deductions, caps, asset limits. Generated from `engine/params/*.json`. |
| [references/rounding.md](references/rounding.md) | You touch any rounding, or a result is off by $1. |
| [references/decision-tree.md](references/decision-tree.md) | You need to know which rules apply to a unit, or why the engine returns INCONCLUSIVE. |

## Ground rules (from AGENTS.md)

- Money is integer cents. No floats, ever (rule 5).
- Every amount comes from a parameter file with a `source`; every rule from a registry excerpt. Never type a number from memory (rule 3). `fy-tables.md` is generated: change the JSON, then run `uv run --frozen python -m tools.skills.fy_tables`. A test fails when the file is stale.
- The engine takes `fiscal_year` as an input and never assumes a year. A year without a parameter file is INCONCLUSIVE.
- When a state option or a missing input decides the result, the engine returns INCONCLUSIVE with the reason; it never guesses.
- A change that lowers any household's benefit needs a `reduces-benefit` ticket and a human (rule 1).
- Never change `engine/` and `reference/` in the same pull request (rule 4).

## Where the code is

| Step | Python engine | Reference engine |
|---|---|---|
| Inputs and state options | `engine/recount_engine/household.py` | `reference/src/calc.ts` |
| Preconditions (INCONCLUSIVE) | `engine/recount_engine/calculate.py` | `reference/src/calc.ts` |
| Asset, gross and net tests | `engine/recount_engine/eligibility.py` | `reference/src/calc.ts` |
| Gross income | `engine/recount_engine/income.py` | `reference/src/calc.ts` |
| Deductions and net income | `engine/recount_engine/deductions.py` | `reference/src/calc.ts` |
| Allotment | `engine/recount_engine/allotment.py` | `reference/src/calc.ts` |
| Rounding | `engine/recount_engine/money.py` | `reference/src/money.ts` |
| Rule IDs and citations | `engine/recount_engine/rules.py` | n/a |
| Parameters | `engine/recount_engine/params.py`, `engine/params/*.json` | `reference/src/tables.ts` |
