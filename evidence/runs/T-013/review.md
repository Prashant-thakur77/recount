# T-013 quality gate (Qodo local review)

Command: `qodo review --base 60f65bb --ticket https://github.com/Prashant-thakur77/recount/issues/58 --extended --context-file <decisions> -- . ':(exclude)web/package-lock.json'` (Qodo CLI 2.9.1; 60f65bb is the merge base with `t/48-reliability`).

| Loop | Findings | Outcome |
|---|---|---|
| 1 | Reliability/remediation_recommended: verified-cost appeals crash the lookback (`engine/recount_engine/household.py`) | **Valid; fixed** in `548bf6e`: `lookback/engine_at.py` leaves a household fact out for a release that predates it (`NEWER_FIELDS`) and reports it as `ignored_fields`. New test `test_a_release_older_than_a_household_fact_runs_without_it` runs `engine-v0.2.0` with `shelter_costs_verified: true` ($240, the release's amount); it fails with the fix removed. |
| 1 | Reliability/remediation_recommended: every engine result gains a new key (`engine/recount_engine/result.py`) | **Not changed, with evidence.** The ticket asks for the hint as a structured result field, so the API documents and returns it, `null` when not set. No committed output dumps a `Result`: E1 output is byte-identical (`cmp`), the lookback history hash is unchanged, and the API contract test compares the API with the engine's own dump. Hiding it when `null` would make API clients test for a missing key. |
| 2 | Observability/remediation_recommended: the lookback audit hides ignored facts (`lookback/engine_at.py`) | **Valid; fixed** in `ab40ec7`: the history row and the issuance ledger entry carry `issuing_release_ignored` / `fixed_release_ignored` when a release did not evaluate a fact; nothing is added for households without one, so existing records are unchanged. Test `test_records_name_the_facts_a_release_did_not_evaluate`. |
| 3 | 0 new, 1 still open (the result-key finding above), 2 resolved | Gate met: the open item is the one recorded above with its evidence. |

No High findings. No Low findings to list.

Local gate on `ab40ec7`: `ruff check`, `ruff format --check`, `mypy` (93 files), `pytest` (all pass except `test_engine_and_reference_agree_on_a_small_corpus`, expected until #63), `tools.verify` 8/8, web `tsc`, build and Playwright 20/20. With the reference fix (#63): pytest 611 passed, reference 41/41, `make compare` 10,566/10,566.

## PR review (Qodo, `/review` on `025918b`)

| Finding | Outcome |
|---|---|
| action_required: reference tests fail on verified costs (`data/golden/households.yaml`, raised on the red commit `81eb97e`) | Expected on this pull request; no change. G19 needs the rule in the TypeScript reference, which rule 4 keeps in #63 (stacked on this branch). There, the reference tests (41/41) and `engine-vs-reference` pass: https://github.com/Prashant-thakur77/recount/actions/runs/46764971007. |
| remediation_recommended: verified-cost appeals crash the lookback | Implemented (`548bf6e`), as in loop 1. |
| remediation_recommended: the lookback audit hides ignored facts | Implemented (`ab40ec7`), as in loop 2. |
| informational: payable-amount helper reads as if it checks status but doesn't (`engine/recount_engine/calculate.py`) | The reading is not right: Python parses `x or 0 if c else 0` as `(x or 0) if c else 0`, so the status check did apply. Rewritten as an explicit `if` so nobody has to know that, in the engine and in the test helper. |
