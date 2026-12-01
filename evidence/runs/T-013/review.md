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
