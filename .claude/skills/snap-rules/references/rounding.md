# Rounding rules

Every rounding step is a named rule (AGENTS.md rule 5) defined in `engine/recount_engine/rules.py` (`ROUNDING_RULES`) and implemented in `engine/recount_engine/money.py`. Percentages are kept as exact fractions of cents (`Exact`) until a named rule rounds them; no float is ever created. The reference engine implements the same rules independently in `reference/src/money.ts`.

## The named rules

| Rule | What it does | Function (`money.py`) | Citation | Registry |
|---|---|---|---|---|
| `ROUND.INCOME_WHOLE_DOLLAR` | Each income calculation to the nearest dollar: 1 to 49 cents down, 50 to 99 cents up | `round_half_up_to_dollar` | 7 CFR 273.10(e)(1)(ii)(A) | REG-273.10-e-1-ii-A |
| `ROUND.NET_30PCT_UP` | 30% of net income up to the next whole dollar (State option 1) | `round_up_to_dollar` | 7 CFR 273.10(e)(2)(ii)(A)(1) | REG-273.10-e-2-ii-A-1 |
| `ROUND.ALLOTMENT_DOWN` | 30% of net income not rounded; the allotment rounded down (State option 2) | `round_down_to_dollar` | 7 CFR 273.10(e)(2)(ii)(A)(2) | REG-273.10-e-2-ii-A-2 |

Quoted text (from the registry):

- REG-273.10-e-1-ii-A: "Round down each income and allotment calculation that ends in 1 through 49 cents and round up each calculation that ends in 50 through 99 cents"
- REG-273.10-e-2-ii-A-1: "The State agency shall round the 30 percent of net income up to the nearest higher dollar"
- REG-273.10-e-2-ii-A-2: "after subtracting the 30 percent of net income from the appropriate Thrifty Food Plan, the State agency shall round the allotment down to the nearest lower dollar"

## Where each rule applies

| Step | Rule | Where |
|---|---|---|
| Earned and unearned income | `ROUND.INCOME_WHOLE_DOLLAR` | `income.py` |
| Earned income deduction (20%) | `ROUND.INCOME_WHOLE_DOLLAR` | `deductions.py` |
| Medical, dependent care, child support | `ROUND.INCOME_WHOLE_DOLLAR` | `deductions.py` |
| Adjusted income | `ROUND.INCOME_WHOLE_DOLLAR` | `deductions.py` |
| Excess shelter deduction | `ROUND.INCOME_WHOLE_DOLLAR`, **once** | `deductions.py` |
| Net income | `ROUND.INCOME_WHOLE_DOLLAR` | `deductions.py` |
| 30% of net income | `ROUND.NET_30PCT_UP` (default, `net_30pct_rounding: round_30pct_up`) or `ROUND.ALLOTMENT_DOWN` (`round_allotment_down`) | `allotment.py` |

## State options that change rounding

- `income_rounding: whole_dollars` (default) applies `ROUND.INCOME_WHOLE_DOLLAR`. `state_tanf_procedure` (REG-273.10-e-1-ii-B) differs by State and returns INCONCLUSIVE.
- `net_30pct_rounding` chooses between REG-273.10-e-2-ii-A-1 and REG-273.10-e-2-ii-A-2. Both are implemented and named on the explanation line.

## Known traps (real bugs and real differences)

- **Excess shelter is rounded once.** Costs minus the *exact* half of adjusted income, then whole dollars. Rounding the half first can take up to $1 from the household. Found by E1 on QC FY2024 and fixed in T-012 (engine) and T-012b (reference).
- **The earned income deduction rounds half up here, down in USDA's QC file.** USDA's QC technical documentation rounds the 20% deduction down; the engine follows REG-273.10-e-1-ii-A. Matching USDA would lower benefits, which rule 1 forbids without a `reduces-benefit` ticket. Reported in `evals/NEGATIVE_RESULTS.md`.
- **The minimum benefit is a table value.** Do not derive it as 8% of the rounded one-person maximum: for FY2027 that gives $24, while the memo sets $25 (`minimum_benefit.note` in `engine/params/fy2027.json`).
- **Income limits are printed already rounded up** (REG-273.9-a-3-i, REG-273.9-a-3-ii). Use the table values; do not recompute them from poverty guidelines.
- Initial-month proration rounds down (REG-273.10-a-1-iii-C) but is not modelled: initial months are INCONCLUSIVE.
