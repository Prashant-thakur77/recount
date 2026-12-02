# T-038: appeal A-022 run end to end

Ticket: https://github.com/Prashant-thakur77/recount/issues/67. The appeal is constructed (`data/appeals/A-022.md`, CONSTRUCTED on line 1).

## The error, and the honest order of events

A homeless household's verified shelter costs of $600 were ignored, and $212 a month was issued. 7 CFR 273.9(d)(6)(i) lets a homeless household claim actual costs "if actual costs are higher and verified", which gives $272. The E2 eval found the error first (PR #57, `evals/disagreements.md`). It became T-013 (#58): a failing test was committed first and went red in CI, and the fix followed in two PRs, engine #60 and reference #63. This constructed appeal was written afterwards, to run a won appeal about that error through every stage.

## The appeal's audited path (`evidence/appeals/A-022/appeal-ledger.jsonl`, 7 entries, chain intact)

| State | Evidence in the ledger entry |
|---|---|
| intake | issue #67, the decision file |
| triage | software error under 7 CFR 273.9(d)(6)(i), ticket #58, first found by E2 |
| reproduce | failing-test commit `81eb97e`, red run 46761424173; reference failing test `eb208ac`, red run 46763658495 |
| fix | PR #60 (engine), PR #63 (reference), release `engine-v0.3.0` (`f382da5`) |
| review | Qodo PR review runs 2257606 (#60) and 2257609 (#63); local review records for T-013 and T-013b |
| guard | green CI run 46765945141; a person must merge |
| (refused) | an agent's attempt to move the appeal to `merged` was refused, and the refusal is ledgered |

`merged` is recorded only once a person has merged **both** #60 and #63 (every pull request the `fix` move names) and GitHub confirms that person merged each one (`lookback/state_machine.py`). After that come `lookback` and `remedy-proposed`, each pointing at the run below.

## The lookback (`evidence/runs/A-022/lookback.json`)

`make lookback APPEAL=A-022 RELEASES="engine-v0.2.0 engine-v0.3.0" FIXED=engine-v0.3.0` (which passes `--preview` and the appeal ledger)

**This is a preview.** The appeal is at `guard`, because #60 and #63 are not merged yet, and the lookback refuses to propose remedies for an appeal that is not at `merged`. A preview run is labelled `"stage": "preview"` in `lookback.json`, its ledger rows say `remedy-preview` (not `remedy-proposed`), and the Who else page shows it as a preview. Once a person merges, `make lookback-proposed` with the same variables runs it for real: it first re-verifies the appeal ledger's chain and asks GitHub again who merged each fix pull request, then records the appeal's `lookback` and `remedy-proposed` moves, pointing at the run. A preview can never replace a proposed run.

- Bisect: `engine-v0.2.0` issues the appealed $212; `engine-v0.3.0` gives the ordered $272.
- Windows: the appellant's window is anchored on the fair-hearing request of 2024-09-03 and counted from the date (REG-273.17-a-1). Every other household's window is anchored on discovery, 2024-10-15, and counted by month (REG-273.17-b).
- Replayed: 531,380 monthly determinations for 44,282 households. 531,300 were unchanged, 72 inconclusive and 8 under-paid.
- Remedies in the preview: the appellant would get 8 months × $60 = $480. Each remedy row points to its issuance entry, and the reference engine gives the same $272 every month.
- Other households found: **0**. Households paid more only if a person verifies their costs (the new verification list): **0**. 0 over-paid, 0 disagreements, 0 adverse actions, 0 envelope refusals.
- Ledger: 90 entries, chain intact, published anchor `71304b24…` found. The review files match their recorded hashes.

## Why no other household was found, and what that does not show

The FY2024 QC caseload has very few homeless households that report shelter costs. T-013 measured 29 of them, and for none of them are actual costs higher than the homeless deduction, so this error under-paid no one else in that history. That is the result, reported as found. The households that do gain from the fix are in the synthetic FY2027 corpus: 99 of 425 homeless households with costs get more once their costs are verified, up to $701 a month (`evidence/runs/T-013/review.md`). The lookback now has a verification list ready for such households. It proposes nothing and only lists them for a person to check.

## Review

Local Qodo review, loop 1: 2 findings.

- **Appeal stalls before remedy-proposed: fixed.** A lookback now either runs for an appeal whose own ledger says `merged` (the state machine records that only after GitHub confirms who merged) and then records `lookback` and `remedy-proposed`, or runs with an explicit `--preview` that is labelled as one in `lookback.json` and on the page. Tests cover the refusals and the merged path. A-001 was rerun as a preview too: its fix (T-012) is not merged either. Its numbers are unchanged.
- **Auditors cannot verify the new run: not valid.** `ledger.jsonl.gz` and `history-A-022.jsonl.gz` are committed; the review was not given the two compressed files.

## Qodo PR review of `26e8c6e` (9 findings)

| Finding | Outcome |
|---|---|
| action_required: a preview can replace an approved run | **Fixed.** A preview is refused when the appeal is at `lookback`, `remedy-proposed` or `closed`, or when the published run is not itself a preview (a run with no stage field, an unreadable summary or a folder without one counts as proposed). Tests: `test_a_preview_never_runs_after_the_appeal_has_a_proposal`, `test_a_preview_never_replaces_a_proposed_run`. |
| Review totals omit verification cases | **Fixed.** "Sent to a person" adds `verification_queue_rows`; the e2e test checks the tile against `lookback.json`. |
| A hand-edited appeal ledger unlocks real remedies | **Fixed.** Before a real run, `Appeal.confirm_merged()` re-verifies the appeal ledger's hash chain and head, checks the `merged` move was made by the person it names (not an agent) and names exactly the fix pull requests, and asks GitHub again who merged each one. A correctly hashed line written by hand does not pass, because GitHub does not record that merge. Tests: `test_a_hand_written_merged_entry_does_not_unlock_remedies`, `test_a_hand_written_merge_by_an_agent_does_not_unlock_remedies`, `test_a_broken_appeal_ledger_does_not_unlock_remedies`, `test_a_merge_github_no_longer_confirms_proposes_nothing`, `test_a_tampered_appeal_ledger_proposes_nothing`. |
| The merge gate passes with only one of the two fix PRs merged | **Fixed.** The `merged` move now takes `prs`, which must equal every pull request the latest `fix` move names (#60 and #63 for A-022), and GitHub must confirm the actor merged each. A fix move that names no pull request cannot be merged. Tests in `tests/lookback/test_state_machine.py`. |
| Malformed approval links crash appeals | **Fixed.** A review anchor is accepted only on a `/pull/` path; the pull request number comes from the match. An `/issues/…#pullrequestreview-…` link is refused without a lookup. |
| A-022 stops at guard, so no remedy is proposed yet | **Correct, and by design.** Only a person can merge #60 and #63; until then the run is a labelled preview. After the merge: record `Appeal.move("<login>", "merged", evidence={"prs": [60, 63], "merged_by": "<login>"})`, then `make lookback-proposed APPEAL=A-022 RELEASES="engine-v0.2.0 engine-v0.3.0" FIXED=engine-v0.3.0`. |
| informational: the make target can never record a real lookback | **Fixed.** `make lookback-proposed` (above); `make lookback` takes `RELEASES` and `FIXED` and passes the appeal ledger when one exists. |
| informational: a run can be published as proposed with no appeal record | **Partly fixed.** The state check, the run, the publish and both appeal moves now happen under one per-appeal lock, so two runs cannot both pass the gate. A failure between the publish and the moves is still possible (for example a full disk); it leaves a published run the appeal ledger does not cite, which a person sees because the appeal is not at `remedy-proposed`. Left for the maintainer. |
| informational: preview runs still ledger remedy proposals | **Fixed.** Preview rows are ledgered as `remedy-preview`; the tile reads "Would be proposed for them (preview)". Both lookbacks were rerun: the numbers are unchanged; the new anchors are A-001 `8f84748b…` (61,140 entries) and A-022 `71304b24…` (90 entries). |

Local Qodo review of these fixes, loop 1 (2 new findings, both fixed): a later `fix` move could shrink the set of pull requests to merge, so `fix_prs()` is now the union of every `fix` move (it can grow, never shrink; test `test_a_later_fix_move_can_add_a_pull_request_but_never_drop_one`); and a `prs` list with a non-integer crashed the move or the gate, so it is now refused and ledgered (tests with `[24, "27"]` and `[24, True]`, and `test_a_hand_written_merge_with_malformed_prs_is_refused_not_a_crash`). The two findings it carried over were the earlier stale ones: the old wording of line 21, and the compressed ledger, which is committed but excluded from the review.

## Qodo PR review of `a3a370f` (3 open)

| Finding | Outcome |
|---|---|
| Any old comment can stand in for remedy approval | **Fixed.** A `closed` move's approval must be a comment, or an approving review, written by the actor on the appeal's own issue or one of its fix pull requests, and it must contain the line `approve remedies <sha256>` naming the remedies file the `remedy-proposed` move recorded. Another comment by the same person, an approval of a different file, one posted elsewhere, a review that only comments, or a proposal with no remedies hash are all refused and ledgered. Tests: `test_a_remedy_approval_must_name_the_proposed_remedies` (6 cases), `test_an_approval_of_exactly_the_proposed_remedies_closes_the_appeal`, `test_a_proposal_without_a_remedies_hash_cannot_be_approved`. |
| Preview households still appear proposed | **Fixed.** In a preview the household table's amount column reads "Would be proposed (preview)"; the e2e test checks the column against the run's stage. |
| A-022 stops at guard, so no remedy is proposed yet | Unchanged, by design: only a person can merge #60 and #63 (see above for the two commands that follow). |

To close the appeal after the remedies are proposed, a person comments on issue #67 (or approves #60 or #63) with the line `approve remedies <remedies_csv_sha256> proposal <hash of the remedy-proposed ledger entry>` (the form changed in the next round, below), then records `Appeal.move("<login>", "closed", evidence={"approved_by": "<login>", "approval_url": "<link to that comment or review>"})`.

## Qodo PR review of `b1b18f6` (3 new)

| Finding | Outcome |
|---|---|
| action_required: preview approval can close a later appeal | **Fixed.** A preview can publish the same remedies file before the real proposal, so the approval must also be written after the `remedy-proposed` move (an edited comment counts from its last edit). An approval from before, from the same second (both clocks count whole seconds, so the order cannot be told; found by the local review of this fix), or with no time, is refused. Tests: two more cases in `test_a_remedy_approval_must_name_the_proposed_remedies`, and `test_an_approval_in_the_same_second_as_the_proposal_is_refused`. |
| Maintainers cannot record the merge as shown | **Fixed.** The instructions now construct the appeal with the person's login in `people` (below); without it the state machine refuses every human move, by design. |
| Preview amounts briefly appear proposed | **Fixed.** The household table is shown only once the run's summary has loaded, so its amount column is never labelled before the run's stage is known. |

How a person records the two human moves (from a checkout, with `gh` signed in as that person):

```python
from pathlib import Path
from lookback.ledger import Ledger
from lookback.state_machine import Appeal

appeal = Appeal(
    "A-022",
    Ledger(Path("evidence/appeals/A-022/appeal-ledger.jsonl")),
    people=frozenset({"<your login>"}),
)
appeal.move("<your login>", "merged", evidence={"prs": [60, 63], "merged_by": "<your login>"})
# then: make lookback-proposed APPEAL=A-022 RELEASES="engine-v0.2.0 engine-v0.3.0" FIXED=engine-v0.3.0
# then, after commenting on issue #67 the line
#   approve remedies <remedies_csv_sha256> proposal <hash of the remedy-proposed ledger entry>
# (both values are in the last entry of evidence/appeals/A-022/appeal-ledger.jsonl):
appeal.move(
    "<your login>",
    "closed",
    evidence={"approved_by": "<your login>", "approval_url": "<link to that comment>"},
)
```

## Qodo PR review of `2761545` (2 new)

| Finding | Outcome |
|---|---|
| Earlier approvals can close an appeal | **Fixed by removing the clock.** Comparing GitHub's time with the local ledger's time breaks when the two clocks differ. The approval line is now `approve remedies <remedies_csv_sha256> proposal <hash of the remedy-proposed ledger entry>`. That entry hash does not exist until the proposal is recorded, so no earlier comment (for example on a preview that published the same file) can contain it, and a later proposal needs a new approval. Tests: the approval cases in `test_a_remedy_approval_must_name_the_proposed_remedies` (an earlier approval of the same file, the file alone) and `test_a_new_proposal_needs_a_new_approval`. |
| Summary errors hide household results | **Fixed.** The household table is shown whenever its own request succeeds; until the summary says the run is not a preview, or if the summary cannot be loaded, the amount column reads "Remedy (stage not known)", never "Proposed". e2e test `Who else: households stay visible with a neutral label when the summary fails`. The local review of that change pointed out that the integrity note lived only with the summary, so without it an altered amount could show unchecked; the household page's own checks are now shown above the table whenever the summary is missing (e2e test `Who else: without the summary, a household page that fails its checks says so`; 22/22 pass). |
