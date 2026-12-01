# T-028 local Qodo review (quality gate)

Ticket: https://github.com/Prashant-thakur77/recount/issues/45

Command: `qodo review --base origin/t/34-lookback --ticket <issue URL> --extended -- . ':(exclude)data/sources/usda/FY-2024-Tech-Doc.pdf'`, run on the uncommitted changes before each commit.

Loops 1 and 2 ran before the answer-key hashes were committed, so every fix to `evals/answer_key.py` landed before the keys were frozen.

| Loop | Scope | Result |
|---|---|---|
| 1 | Commit 1 (targets, mutants, answer key, tests) | 3 new (3 remediation recommended) |
| 2 | Commit 1 after fixes | 1 new (informational), 1 still open, 2 resolved |

| Finding | Loop | Fix or reason |
|---|---|---|
| Answer key can omit under-paid rows (rows where the correct engines disagree were only counted) | 1 | Fixed. Rows whose truth is INCONCLUSIVE or where the reference and Python engines disagree are now listed under `contested` in the key, with both engines' results, so a remedy on such a row is reported, not silently dropped (test `test_rows_are_scored_against_the_reference_where_the_python_engine_agrees`) |
| Key verification overwrites existing keys | 1 | Fixed. `main` writes nothing unless the new keys match the recorded hashes (or none are recorded yet), in both `--check` and normal mode (test `test_keys_that_do_not_match_the_recorded_hashes_are_never_written`) |
| Answer key relies on lookback code (`lookback.history`) | 1, 2 | Kept, by design. The ticket says the mutant issues the seeded history from `lookback/history.py`; that module is the shared input data (QC units and seeded earnings), not lookback logic. The key imports nothing else from `lookback/` (test `test_the_answer_key_shares_no_code_with_the_lookback`), runs the engines with its own child process, and records `history_sha256` in every key; the E3 runner stops if the history it replays has a different hash |
| Blocked B3 cannot get a hashed key under `e3-r1` (informational) | 2 | Correct, and intended. A key added after the hash commit must not join a run whose hashes are already committed; once a cited FY2023 table exists, B3 needs a new run name with its own hash commit before its run |
