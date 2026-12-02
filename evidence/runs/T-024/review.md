# T-024 local Qodo review (quality gate)

Ticket: https://github.com/Prashant-thakur77/recount/issues/40

| Loop | Result |
|---|---|
| 1 | 6 new (2 action required, 4 recommended) |
| 2 | 1 new, 1 still open, 5 resolved |
| 3 | 0 new, 1 still open (the `.dockerignore` finding, not valid: see below), 1 resolved |

| Finding (loop 1) | Fix |
|---|---|
| Clean web installations fail | Not valid: `web/package-lock.json` includes `@types/node` (it was installed with `npm install --save-dev`). Loop 1 had the lockfile excluded from its input; loop 2 includes it |
| Deployment image builds cannot copy runs | Not valid: `docker build .` succeeds and the image contains exactly `lookback.json`, `remedies-A-001.csv`, `caseworker-queue.json` and `inconclusive.json`; a request inside the container returned both checks true for A-001 |
| Damaged remedies return a server error | Bad UTF-8, missing columns and non-integer amounts now give failed checks and an `error`, with no crash (three tests). A damaged `lookback.json` is a clear 500 |
| Older responses replace selected cases | Every request applies its answer only while its appeal and page are still selected; switching appeals clears the old data first |
| Households lose their month-by-month detail | The table lists every month, joining consecutive ones ("Oct 2023 to Nov 2023, Jun 2024"); differing amounts open into a per-month list (e2e test with a gapped household) |
| Updated runs can retain stale checks | The cache key is each file's name, inode, size, mtime and ctime; a file rewritten with its old mtime put back is reloaded (test) |

| Finding (loop 2) | Fix |
|---|---|
| Queue damage hides or invents cases | A missing, damaged or non-list queue file is an `error` on the queue endpoint, never an empty queue or an invented case; the over-paid and inconclusive counts are checked against the run's summary; the page shows the error and no "none" message (four tests) |
| Deployment image builds cannot copy runs (repeated) | Not valid, and left open on purpose: Docker matches ignore rules per file, so the `!evidence/runs/*/...` exceptions re-include those files under the excluded tree. `docker build .` on this branch succeeds and `find evidence -type f` inside the image lists exactly the four published files |

Local: API and smoke tests pass, 11 Playwright tests pass, ruff, mypy and verify clean; image built and checked.

## PR review (Qodo, PR #44 at b5f66ed)

| Finding | Fix |
|---|---|
| Damaged remedies can appear trusted | The integrity line now combines the summary's checks with the household page's own checks and error, so a file that changes between the two requests shows as untrusted |
| Deployment image builds cannot copy runs | Not valid, and now checked by Docker itself: `tests/tools/test_docker_context.py` builds a throwaway image from the real context with the real `.dockerignore` and asserts it holds exactly the published files for each run. It passes. `disagreements.json` was added to the exceptions |
| One damaged run hides every lookback | Each run in the list is loaded on its own; a damaged one is listed with an `error`, and the others still load (tests) |
| The shown ledger check fails on a fresh checkout | The page gives the full command: `gunzip -k` the committed `ledger.jsonl.gz`, then `ledger verify ... --anchor <hash>` |
| Deploy smoke test misses a broken queue | The smoke test also calls `/queue` and fails on any queue error (test) |
| Changed case details pass queue checks | The run now hashes its review files into its ledger and `lookback.json` (PR #38); the API compares each file's sha256 with that record, so a changed amount or reason is an error even when the count is unchanged (tests) |
| Malformed summaries crash every run view | Nested sections that are not objects count as failed totals, not a crash (tests) |
| A failed page load error never clears (informational) | Paging errors have their own state, cleared on the next successful page |

The caseworker queue also lists the new `disagreements.json` cases (fixed engine and reference differ), with no action.

Local: all pytest tests pass (including the Docker context test), 16 Playwright tests pass, ruff, mypy and verify clean.

## Qodo PR review of de9f1e2

Red commits: `9ff7de6` (tests for the four PR findings), `4c4353b` (tests for the two local-review findings). Fixes: `1b44862`, `8a7a96f`.

| Finding | Outcome | Tests |
|---|---|---|
| A damaged summary crashes Who else | Fixed: a `lookback.json` missing anything the pages read (the `window` months; `classes`, `appellant`, `other_households` and `ledger_head` objects; integer counts and cents; the ledger anchor hash) is a clear 500 "lookback.json is damaged: <why>" for that run only; `/api/lookbacks` lists it with an `error` and the other runs still load | `test_a_summary_the_pages_cannot_show_is_a_clear_error` (9 cases), `test_one_damaged_summary_does_not_hide_the_other_runs` (now always a 500) |
| A damaged review path hides all runs | Fixed: any read failure of a review file (a directory, no permission) is a queue `error` for that run ("cannot be read"); an unreadable `lookback.json` is a 500 for that run and an unreadable remedies file a failed check | `test_an_unreadable_review_file_is_an_error_and_hides_no_run` |
| The page can certify mismatched run data | Fixed: the summary and household answers both carry `run`, the sha256 of `lookback.json`; the page certifies the figures only when both name the same run, otherwise the integrity line is an alert asking for a reload | `test_both_answers_name_the_run_they_come_from`; e2e "Who else: a household page from another version of the run is not certified" |
| A malformed case crashes the queue page | Fixed: the API reports a disagreement without both `fixed` and `reference` outcome objects as a queue error; the page shows such a case as "missing" under an alert instead of crashing. The test fixture's disagreement now has the outcomes a real run writes | `test_a_disagreement_without_both_outcomes_is_an_error` (3 cases), `test_the_queue_lists_disagreements`; e2e "Caseworker queue: a disagreement without engine outcomes is an error, not a crash" |

Local Qodo review (base `origin/t/40-who-else`):

| Loop | Result |
|---|---|
| 1 | 2 new: "Missing household data appears verified" (a failed household request left the green note) and "Damaged ledger anchors pass validation" (`ledger_head.hash` unchecked). Both valid and fixed; tests: e2e "Who else: figures are not certified when the households fail to load", `test_a_summary_the_pages_cannot_show_is_a_clear_error[ledger_head1]` |
| 2 | 0 new, 0 open, 2 resolved: clean |

Local: `make lint` clean, all pytest tests pass, `tsc --noEmit` clean, 20 Playwright tests pass, `make verify` 4/4.
