# T-013b red before green (paired with T-013, #58)

1. **Red:** commit `eb208ac` adds only `reference/test/homeless.test.ts` and the `if_costs_verified_allotment_cents` check in `reference/test/golden.test.ts`. CI run https://github.com/Prashant-thakur77/recount/actions/runs/46763658495: `unit` failed (https://github.com/Prashant-thakur77/recount/actions/runs/46763658495/job/143058524716) and `engine-vs-reference` failed (https://github.com/Prashant-thakur77/recount/actions/runs/46763658495/job/143058524580), because the engine (#60) claims verified higher costs and the reference did not. In `unit`, pytest's small-corpus comparison stops `make test` before vitest runs; run locally on that commit, vitest failed 25 of 40 tests.
2. **Green:** `8205e0e` makes the reference run its pipeline on actual costs too when a homeless household has shelter costs, use them only when verified and they pay more, and report the higher amount when unverified. CI run https://github.com/Prashant-thakur77/recount/actions/runs/46764254677: all six jobs pass. Locally: reference 41/41, `make compare` agrees on 10,566 of 10,566 households (21 golden, 10,120 seeded corpus, 425 verified copies of the homeless corpus households with costs).

The unverified higher amount is not in the CLI output `tools/compare_engines` reads, so it was cross-checked separately on the seeded corpus: the engine and the reference give the same `if_costs_verified_allotment_cents` on all 10,120 households (99 carry one).

No file under `engine/` changed in this PR (rule 4).
