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

`merged` is recorded only once a person merges #60 and #63 and GitHub confirms who merged (`lookback/state_machine.py`). After that come `lookback` and `remedy-proposed`, each pointing at the run below.

## The lookback (`evidence/runs/A-022/lookback.json`)

`python -m lookback.run --appeal A-022 --seed 20240930 --as-of 2024-10-15 --releases engine-v0.2.0 engine-v0.3.0 --fixed engine-v0.3.0 --appeal-ledger evidence/appeals/A-022/appeal-ledger.jsonl --preview`

**This is a preview.** The appeal is at `guard`, because #60 and #63 are not merged yet, and the lookback refuses to propose remedies for an appeal that is not at `merged`. A preview run is labelled `"stage": "preview"` in `lookback.json`, and the Who else page shows it as a preview. Once a person merges, the same command without `--preview` records the appeal's `lookback` and `remedy-proposed` moves, pointing at the run.

- Bisect: `engine-v0.2.0` issues the appealed $212; `engine-v0.3.0` gives the ordered $272.
- Windows: the appellant's window is anchored on the fair-hearing request of 2024-09-03 and counted from the date (REG-273.17-a-1). Every other household's window is anchored on discovery, 2024-10-15, and counted by month (REG-273.17-b).
- Replayed: 531,380 monthly determinations for 44,282 households. 531,300 were unchanged, 72 inconclusive and 8 under-paid.
- Remedies in the preview: the appellant would get 8 months × $60 = $480. Each remedy row points to its issuance entry, and the reference engine gives the same $272 every month.
- Other households found: **0**. Households paid more only if a person verifies their costs (the new verification list): **0**. 0 over-paid, 0 disagreements, 0 adverse actions, 0 envelope refusals.
- Ledger: 90 entries, chain intact, published anchor `8c54cf68…` found. The review files match their recorded hashes.

## Why no other household was found, and what that does not show

The FY2024 QC caseload has very few homeless households that report shelter costs. T-013 measured 29 of them, and for none of them are actual costs higher than the homeless deduction, so this error under-paid no one else in that history. That is the result, reported as found. The households that do gain from the fix are in the synthetic FY2027 corpus: 99 of 425 homeless households with costs get more once their costs are verified, up to $701 a month (`evidence/runs/T-013/review.md`). The lookback now has a verification list ready for such households. It proposes nothing and only lists them for a person to check.

## Review

Local Qodo review, loop 1: 2 findings.

- **Appeal stalls before remedy-proposed: fixed.** A lookback now either runs for an appeal whose own ledger says `merged` (the state machine records that only after GitHub confirms who merged) and then records `lookback` and `remedy-proposed`, or runs with an explicit `--preview` that is labelled as one in `lookback.json` and on the page. Tests cover the refusals and the merged path. A-001 was rerun as a preview too: its fix (T-012) is not merged either. Its numbers are unchanged.
- **Auditors cannot verify the new run: not valid.** `ledger.jsonl.gz` and `history-A-022.jsonl.gz` are committed; the review was not given the two compressed files.
