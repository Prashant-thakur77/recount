# T-012 red before green

Found by E1 (`evals/results/e1.json` before the fix): 2,288 of 44,275 QC FY2024 units, cause "excess shelter deduction: engine rounds half of income before subtracting; USDA rounds once".

1. **Red:** commit `8105dff` adds only `engine/tests/test_engine_shelter_rounding.py` (a QC FY2024 unit: deduction $1,193, benefit $217 per USDA). CI run https://github.com/Prashant-thakur77/recount/actions/runs/46743079914, job `unit` failed: https://github.com/Prashant-thakur77/recount/actions/runs/46743079914/job/142985231710 (`assert -119200 == -119300`). Other jobs passed.
2. **Green:** the fix commit subtracts the exact half of adjusted income and rounds the deduction once.

## Effect (E1, same 44,275 units)

| | Before | After |
|---|---|---|
| Exact match | 91.72% | 96.37% |
| Exact match, weighted by FYWGT | 90.22% | 95.05% |
| Within $5 | 99.99% | 99.99% |
| Shelter double-rounding mismatches | 2,288 | 0 |

No household's benefit goes down: rounding once never gives a smaller deduction than rounding the half up first (property test in the engine tests).

## Expected disagreement

The TypeScript reference rounds the same way the old engine did, so `engine-vs-reference` and the small-corpus comparison test disagree on this PR. That is the two-engine gate working. Rule 4 keeps the reference fix in its own PR, stacked directly on this one.
