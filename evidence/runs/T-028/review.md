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
