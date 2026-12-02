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

## PR review (Qodo, PR #38)

The latest review of the head was skipped by Qodo; these findings come from its previous completed run and all still applied.

| Finding | Fix |
|---|---|
| Households can receive the wrong window | Each household's window is fixed before any row is chosen (SPEC 6 step 3). The appellant's anchor is the earliest of the restoration request, the fair-hearing request (2024-08-01 for A-001) and the discovery, and the window follows that anchor's rule: by date for a request or hearing (REG-273.17-a-1), by month for discovery (REG-273.17-b). Every other household is anchored on the discovery by this run. No usable anchor, or a judicial action, gives INCONCLUSIVE. Both windows go into the run-start entry and `lookback.json`, and each issuance entry records the rule that admitted it. The 12-month limit is read from `lookback/restoration.json`, which is checked against its registry quote (tests) |
| Agents can merge or close appeals | The `human` flag is gone. A move to `merged` or `closed` needs an actor on the appeal's list of people, and agent or bot names can never be listed. The move must name the PR and who merged it (or who approved), and that person must be the actor. Each refusal is ledgered (tests) |
| Readers can lose a run during publishing | Publishing swaps the two folders in one atomic step (`renameat2` RENAME_EXCHANGE), so the published path always holds a complete run. Where that is unavailable, it falls back to two renames with rollback (tests for both) |
| Review files can change undetected | The sha256 of `caseworker-queue.json`, `inconclusive.json` and `disagreements.json` goes into the run-end ledger entry and `lookback.json`; the API checks them |
| Disputed rows get no human-review output | DISAGREE rows go to `disagreements.json` with both engines' answers and the issuance entry they point to. The caseworker queue lists them (PR #44) |

Full run after these fixes (`make lookback`): the same totals as before (531,379 determinations; the appellant gets 7 rows and $7; 4,203 other households get 30,526 rows and $30,526; 72 inconclusive; 0 disagreements, 0 over-paid, 0 adverse actions, 0 envelope refusals). Ledger: 61,140 entries, chain intact, published anchor found. The review-file hashes match.

## PR review round 2 (Qodo, PR #38)

| Finding | Fix |
|---|---|
| An agent can record a human merge under a listed name | A caller's word is no longer enough. A move to `merged` asks GitHub who merged the PR (`merged_by.login`). A move to `closed` needs an approval URL, a comment or review in this repository, whose author GitHub reports. Both must equal the actor. If GitHub can't be reached, the move is refused. Tests cover a forged name, an unmerged PR, a forged approval, an offline GitHub, and URLs outside this repository. Against live GitHub, the author of a real comment on PR #24 resolved correctly, and #24 correctly reports as not merged |

## Qodo PR review of `2984cbf`: "Unrelated comments can close an appeal" (action_required)

Valid, and fixed further up the same stack rather than here, because the fix needs the appeal's own issue and fix pull requests, which the appeal ledger records only from T-038 on: in PR #71, `merged` must name every pull request the `fix` move recorded and GitHub must confirm the same person merged each one (`76edb9b`), and `closed` needs a comment or approving review by that person on the appeal's issue or a fix pull request, with the line `approve remedies <sha256> proposal <ledger hash>` naming exactly the proposal it approves (`b1b18f6`, `ce137f8`). Merging this pull request alone leaves the weaker check; the stack merged in order closes it.
