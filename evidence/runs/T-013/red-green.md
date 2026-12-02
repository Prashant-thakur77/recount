# T-013 red before green

Found by E2 (`evals/disagreements.md` on PR #57, class `homeless deduction: oracle takes the higher excess shelter deduction`): with `homeless_shelter_deduction` set, the engine ignored `shelter_costs_cents` even when claiming the actual costs would pay the household more. 7 CFR 273.9(d)(6)(i) (`REG-273.9-d-6-i`): "a homeless household may choose to claim actual costs under paragraph (d)(6)(ii) of this section instead of the homeless shelter deduction if actual costs are higher and verified."

1. **Red:** commit `81eb97e` adds only the tests: golden G19 to G21 (`data/golden/households.yaml`), the hint check in `engine/tests/test_engine_golden.py` and `engine/tests/test_engine_homeless_actual_costs.py`. CI run https://github.com/Prashant-thakur77/recount/actions/runs/46761424173: `unit` failed (https://github.com/Prashant-thakur77/recount/actions/runs/46761424173/job/143050727670: `ValidationError` for `shelter_costs_verified`, `'Result' object has no attribute 'if_costs_verified_allotment_cents'`), and `lint-types`, `engine-vs-reference` and `e2e` failed on the same missing field.
2. **Green (engine):** `add9217` (engine, API, comparison tool), `93b3d42` (calculator UI), then two lookback commits from the review. CI run https://github.com/Prashant-thakur77/recount/actions/runs/46763508210 (`ab40ec7`): `lint-types`, `invariants`, `qc-fidelity` and `e2e` pass. `unit` fails only on `test_engine_and_reference_agree_on_a_small_corpus` and `engine-vs-reference` fails: the TypeScript reference does not have the rule yet. That is the two-engine gate working; rule 4 keeps the reference fix in its own PR (#63, stacked on this one), as with T-012/T-012b.
3. **Green (both engines):** PR #63 run https://github.com/Prashant-thakur77/recount/actions/runs/46764254677 (`8205e0e`): all six jobs pass, including `engine-vs-reference`.

## Golden cases (worked by hand in `working`)

| Case | Household | Homeless deduction | Actual costs | Result |
|---|---|---|---|---|
| G19 | 1 person, earned $800, homeless, costs $600, verified | net $217, $240 | $600 - $211.50 = $388.50 -> $389; net $34; $295 | **$295**, net $34 |
| G20 | the same, verification not stated | $240 | $295 | **$240**, net $217, `if_costs_verified_allotment_cents` 29500 |
| G21 | 1 person, earned $800, homeless, costs $300, verified | $240 | $300 - $211.50 = $88.50 -> $89; net $334; $205 | **$240** (homeless deduction kept) |

## No household changes unless it states verified costs

| Check | Before | After |
|---|---|---|
| Golden G01 to G18 and the 10,120-household seeded corpus (seed 20270): status, allotment, net income, reasons | | 0 of 10,138 differ (99 corpus households gain the note line) |
| E1 (`python -m evals.e1_qc_fidelity`, QC FY2024 file SHA-256 `e871a8e9…f793b`, as in `evals/results/e1.json`) | `evals/results/e1.json` SHA-256 `7c7ce9bdfdd2875bb5d50e102fb7c3145a6582039e1a4238a6641aefb8dc50cc` | rerun SHA-256 `7c7ce9bdfdd2875bb5d50e102fb7c3145a6582039e1a4238a6641aefb8dc50cc`; `cmp` reports no difference; baseline check passes |
| Lookback A-001 history (`history_sha256`, seed 20240930) | `683edba2fb6862fe162b565f47b0cb334d1003e0c19126627da2ddf46a1713f7` | the same: an unstated `shelter_costs_verified` is left out of every dump |
| E2 (`make e2` from PR #57's branch with this engine on `PYTHONPATH`, written to a scratch file; `e2.json` not changed here) | | every number identical; the only change is the new note line in 7 example explanations |

QC FY2024: 29 units are homeless with shelter costs; none would be paid more on actual costs, so E1 has no notes either.

## Effect when costs are verified

`tools/compare_engines` now adds a verified copy of each homeless corpus household with shelter costs (425; the corpus and its SHA-256 are unchanged). On those copies, against the same households unverified:

| | Households |
|---|---|
| Higher allotment (actual costs used) | 99, +$22,207.00 a month in all, at most +$701.00 |
| Of which become eligible | 4 |
| Same status and amount (homeless deduction kept) | 326 |
| Lower | 0 |

For every one of the 99 the unverified result's `if_costs_verified_allotment_cents` equals the verified allotment (property test, and checked here). These are the E2 class 2 and class 4 rows with costs (98 compared in E2, plus one E2 left INCONCLUSIVE). E2 rows H00086 ($5,554 -> $6,153) and H06040 (INELIGIBLE -> ELIGIBLE $511) reach the oracle's amounts exactly once verified (`test_e2_rows_reach_the_oracle_when_costs_are_verified`).

No household's benefit goes down (rule 1 not engaged): a property test over 500 generated homeless households (FY2024 and FY2027, every area, both 30% rounding options) checks that verification never lowers the amount or the status.
