# T-022 + T-023 local Qodo review (quality gate)

Ticket: https://github.com/Prashant-thakur77/recount/issues/34

| Loop | Result |
|---|---|
| 1 | 8 new (4 action required, 4 recommended) |
| 2 | 5 new, 0 still open, 8 resolved |
| 3 | 0 new, 5 reported still open: stale. Each one quotes code that is no longer in the branch (for example the `_publish` body without the rollback and lock); the PR review is the arbiter |

| Finding (loop 1) | Fix |
|---|---|
| History rows omit version and amount | Each run writes `history-<appeal>.jsonl.gz`: one row per determination with `unit_id`, `month`, `issuance_date`, `inputs_hash`, `engine_version`, `status`, `issued_cents` |
| Remedies CSV missing from the evidence | It is committed (`evidence/runs/A-001/remedies-A-001.csv`, hash in `lookback.json`). The local review filters its input and did not receive it |
| Ledger chain not committed, only head | The full chain is committed compressed (`ledger.jsonl.gz`), next to its `.head`; `make lookback` rebuilds and verifies it. The review did not receive the binary file |
| Out-of-window rows get an unlisted label | Rows outside the 7 CFR 273.17(b) window are no longer classified at all; they are counted in `outside_window` |
| A failed rerun destroys the prior audit trail | A run writes to a staging folder and replaces `evidence/runs/<appeal>` only on success (tests for both outcomes) |
| The appellant receives no replay remedy | A-001 lists its issued months; the run replays them with everyone else and reports the `appellant` and `other_households` totals separately (test) |
| Inconclusive cases cannot be identified | `inconclusive.json` lists each record with the three statuses and the engine's reasons |
| Concurrent lookbacks can fail extraction | Each extraction uses its own staging folder; a release finished by another process first is accepted |

| Finding (loop 2) | Fix |
|---|---|
| Reported remedy totals disagree with the committed A-001 run | `lookback.json` now splits the totals: `appellant` (7 rows, $7) and `other_households` (4,203 households, 30,526 rows, $30,526). The PR text quotes these fields |
| A publish failure hides the prior audit trail | If the swap fails, the previous run is renamed back; a swap interrupted by a crash is completed by the next publish (tests) |
| Parallel runs can interrupt publication | Publishing takes a per-appeal lock file |
| Archived issuance amounts lack a hash | `issued_history_rows_sha256` (the archived rows with amounts and statuses) goes into the run-end ledger entry and `lookback.json` |
| Replay totals omit the appellant's months | `determinations` counts everything classified (531,379); `qc_determinations` (531,372) and `appellant_determinations` (7) are reported separately |

Full run (`make lookback`): 531,379 determinations, 30,533 underpaid, 72 inconclusive, 0 overpaid, 0 adverse actions, 0 envelope refusals; ledger 61,140 entries, chain intact.
