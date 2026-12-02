# T-028 local Qodo review (quality gate)

Ticket: https://github.com/Prashant-thakur77/recount/issues/45

Command: `qodo review --base origin/t/34-lookback --ticket <issue URL> --extended -- . ':(exclude)data/sources/usda/FY-2024-Tech-Doc.pdf'`, run on the uncommitted changes before each commit.

Loops 1 and 2 ran before the answer-key hashes were committed, so every fix to `evals/answer_key.py` landed before the keys were frozen.

| Loop | Scope | Result |
|---|---|---|
| 1 | Commit 1 (targets, mutants, answer key, tests) | 3 new (3 remediation recommended) |
| 2 | Commit 1 after fixes | 1 new (informational), 1 still open, 2 resolved |
| 3 | Runner, lookback changes, results (uncommitted, before the run commit) | 7 new (all action required), 2 still open. Six of the seven came from base drift, see below |
| 4 | Same, after merging the moved base twice (`f62ed84`, `f836d39`) and rerunning E3 | 1 new (action required), 0 still open; the loop-3 findings no longer appear |

| Finding | Loop | Fix or reason |
|---|---|---|
| Answer key can omit under-paid rows (rows where the correct engines disagree were only counted) | 1 | Fixed. Rows whose truth is INCONCLUSIVE or where the reference and Python engines disagree are now listed under `contested` in the key, with both engines' results, so a remedy on such a row is reported, not silently dropped (test `test_rows_are_scored_against_the_reference_where_the_python_engine_agrees`) |
| Key verification overwrites existing keys | 1 | Fixed. `main` writes nothing unless the new keys match the recorded hashes (or none are recorded yet), in both `--check` and normal mode (test `test_keys_that_do_not_match_the_recorded_hashes_are_never_written`) |
| Answer key relies on lookback code (`lookback.history`) | 1, 2 | Kept, by design. The ticket says the mutant issues the seeded history from `lookback/history.py`; that module is the shared input data (QC units and seeded earnings), not lookback logic. The key imports nothing else from `lookback/` (test `test_the_answer_key_shares_no_code_with_the_lookback`), runs the engines with its own child process, and records `history_sha256` in every key; the E3 runner stops if the history it replays has a different hash |
| Blocked B3 cannot get a hashed key under `e3-r1` (informational) | 2 | Correct, and intended. A key added after the hash commit must not join a run whose hashes are already committed; once a cited FY2023 table exists, B3 needs a new run name with its own hash commit before its run |

### Loop 3: base drift

`origin/t/34-lookback` moved from `26b75af` (where this branch started) to `1db94d4` while this ticket was in progress. The review diffs against the moving base, so the base's new code (per-household restoration windows, the disagreements file, hashed review files, the state machine's identity check, the deploy rollback wait, the ECR keep rule, the streamed ledger reader) showed up as if this branch had removed it. Fix: merged `origin/t/34-lookback` into this branch (merge commit `f62ed84`, no history rewritten) and redid the `replay()` extraction on top of the new `lookback/run.py`. The answer key is unaffected: the engine, the reference engine and the history are unchanged by the merge (`make e3` rebuilt the keys and they matched `e3-r1.sha256`), and E3 was rerun on the merged code.

| Finding (loop 3) | Fix or reason |
|---|---|
| Invalid appeal remedies: one discovery window replaces the appellant's window and the judicial-action check | Fixed by the merge. `replay()` now takes `window_for(determination)`, so `_run` keeps the appellant's own window (`appellant_window`) and `None` (a person decides) for a judicial action; E3 gives every household the discovery window, since no household in the simulated history has a request or hearing date of its own. A-001 rerun: `lookback.json` (apart from the ledger head), the remedies CSV and all three review files are byte-identical to the committed run |
| Disputed benefit rows miss human review | Fixed by the merge: `replay()` collects `disagreements`, `_run` writes `disagreements.json`, and E3 writes `disagreements.json.gz` per class (test `test_replay_remedies_underpaid_rows_and_queues_overpaid_rows` now covers a DISAGREE row and a household with no window) |
| Review files lose their audit protection | Fixed by the merge for A-001; E3 also hashes its caseworker queue, inconclusive and disagreements files into each run-end ledger entry (`review_files_sha256`) |
| Agents can mark remedies approved (`lookback/state_machine.py`) | Not in this branch's diff after the merge: the base's identity and evidence check is now on this branch unchanged |
| Live release images can be expired (`infra/aws-setup.sh`) | Same: base drift, not touched by this branch |
| Failed deployments can leave bad code live (`deploy.yml`) | Same: base drift, not touched by this branch |
| Unicode entries break the audit ledger (`lookback/ledger.py`) | Same: base drift; this branch does not touch `lookback/ledger.py` after the merge |
| Answer key relies on lookback code; blocked B3 | Unchanged, see loops 1 and 2 |

### Loop 4

| Finding (loop 4) | Fix or reason |
|---|---|
| Reviewers cannot inspect the E3 keys (`evals/answer_keys/e3-r1/` not in the checkout) | Not valid for the committed branch: the published keys (`evals/answer_keys/e3-r1/<class>.json.gz`) are committed in the run commit. The local review did not see them because the review command excluded that folder (compressed binary files the local review cannot read). Check from a clean checkout: `cd evals/answer_keys/e3-r1 && for f in *.json.gz; do echo "$(gunzip -c $f \| sha256sum \| cut -d' ' -f1)  ${f%.gz}"; done \| diff - ../e3-r1.sha256` |

The loop-4 output file also contained findings for `api/ask.py` and an Ask page, which do not exist on this branch (the local review CLI printed another session's results into the same output); they are not findings on this change.

Gate state: loops 1 to 4 made progress each time; no valid action-required or recommended finding is left open on this branch. The GitHub-side review on the pull request is the arbiter for the committed binary files.

## Pull request review round at `d748d69`

Qodo's review of the pull request at `d748d69` left seven findings. Fixed in `d83930a` and the commit after it, with E3 rerun (results and evidence regenerated by `make e3`; every count, rate and amount unchanged).

| Finding | Fix or reason |
|---|---|
| A new run erases earlier audit evidence (action required) | Fixed. Evidence goes to `evidence/runs/T-028/<run>/<class>/`, so a run only ever replaces its own folder; the e3-r1 evidence moved to `evidence/runs/T-028/e3-r1/` (test `test_a_new_run_keeps_earlier_runs_evidence_and_drops_the_bulk_history`) |
| Future engine edits silently change E3's truth | Fixed. The answer key's Python engine is the `engine-v0.2.0` tag extracted from git and run in a child process, the same release the lookback replays with; `evals/answer_key.py` no longer imports `recount_engine` in-process. The rebuilt keys still hash to `e3-r1.sha256` (test `test_the_python_truth_is_pinned_to_the_base_release_not_the_working_tree`) |
| Wrong remedies inflate row recall | Fixed. Row recall counts only remedies with the key's exact amounts; `missed` now includes rows whose remedy has another amount (reported under "REMEDY WITH A DIFFERENT AMOUNT"), and a household is found only with at least one exact remedy; the headline uses the same numerator (tests `test_precision_and_recall_on_rows_and_households`, `test_a_household_with_only_wrong_amount_remedies_is_not_recovered`) |
| Commit-order claim is hardcoded true | Fixed. `hash_commit_is_ancestor` is computed with `git merge-base --is-ancestor` and the run stops if it is false; `adverse_actions` is counted from each class's ledger and the class target `no_adverse_actions` checks it (tests `test_the_hash_commit_ancestry_is_checked_not_assumed`, `test_adverse_actions_are_counted_from_the_ledger`, `test_an_adverse_ledger_entry_is_reported_not_hardcoded_to_zero`) |
| Full runs retain gigabytes of history | Fixed. `Replay.history_rows` is cleared once it is hashed, so the classes kept for scoring no longer each hold 531,372 serialized rows. The rerun peaked at 3.2 GB resident (the per-row verdicts are still kept, since scoring needs them after every class has run) |
| B3 class is never replayed or scored | B3 still cannot be replayed honestly: it needs a cited FY2023 table and the FY2023 COLA memo could not be downloaded (HTTP 403); values may not be typed from memory. It is now explicit rather than silently dropped: the B3 entry has `scored: false` and a `not_scored` note, and the headline has an item "Bug classes INCOMPLETE (not replayed or scored, in no total below)" naming B3 and its reason; rate labels say "classes run", not "all classes" (test `test_the_headline_is_computed_from_the_per_class_results`) |
| A failed audit step crashes instead of stopping (informational) | Left unchanged for the maintainer (AGENTS.md quality gate: Low findings are listed, not fixed). An `AuditStop` from bisect or ledger verification inside a class still ends the run with a traceback rather than a `stop:` line; either way the run fails and writes no result |

A second local review loop found two more, both fixed before the rerun: "later evaluation runs cannot start" (step 1 stopped whenever `evals/results/e3.json` existed at the hash commit, which is always true for a run after e3-r1; it now stops only when that file already holds the same run's result, tests `test_only_a_result_for_the_same_run_blocks_the_start`, `test_the_results_run_is_read_from_the_commit`) and "wrong rows inflate household precision" (a household is now precise only when every remedy proposed for it is exact, test `test_a_household_remedied_for_a_month_it_was_not_harmed_is_not_precise`). E3 was rerun with both.

First local review loop on these changes: one new finding ("wrong-amount remedies hide missed rows": `missed` still excluded rows with a wrong-amount remedy) was fixed before the commit; "readers see stale E3 results" and "published evidence uses the old run path" were closed by the rerun; "reviewers cannot inspect the E3 keys" is the known false positive from excluding the compressed keys from the local review.
