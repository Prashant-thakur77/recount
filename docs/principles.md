# Working principles

These are the principles Recount's factory works by. The binding text is in [AGENTS.md](../AGENTS.md); this page shows each one as it has actually been applied in this repository, with a pull request or evidence file you can check.

## Red Before Green

A fix for a bug or an appeal starts with a test that reproduces it, pushed as its own commit, and CI has to show that test failing before the fix lands. A fix without a failing reproduction is a claim.

Example: E1 found that the engine rounded half of income before subtracting it from shelter costs. Commit `8105dff` added only `engine/tests/test_engine_shelter_rounding.py`, and CI's `unit` job failed with `assert -119200 == -119300` ([run 46743079914](https://github.com/Prashant-thakur77/recount/actions/runs/46743079914/job/142985231710)). The fix came in the next commit, `b93bae9` ([PR #24](https://github.com/Prashant-thakur77/recount/pull/24), [`evidence/runs/T-012/red-green.md`](https://github.com/Prashant-thakur77/recount/blob/60f65bb9ff10290cd7c5ff57bf3d712d8950f6fb/evidence/runs/T-012/red-green.md)). The `repro-first` job in [PR #42](https://github.com/Prashant-thakur77/recount/pull/42) now checks this on every PR linked to a `bug` or `appeal` ticket; replayed on PR #24's history it reports that the new test file fails on the merge-base ([`evidence/runs/T-026/sanity.md`](https://github.com/Prashant-thakur77/recount/blob/28125641f2cf7da1a314e1b33723233a5cfb3bba/evidence/runs/T-026/sanity.md)).

## No silent reductions

A change that lowers any household's benefit needs a ticket labelled `reduces-benefit` and a person's approval. Recount acts on its own only in a household's favour.

Example: USDA's quality-control file rounds the 20% earned-income deduction down, while 7 CFR 273.10(e)(1)(ii)(A) rounds 50 cents and up. Matching USDA would lower benefits, so the engine keeps the regulation's rounding and the 1,252 cases that differ for that reason are published as a negative result ([`evals/NEGATIVE_RESULTS.md`](https://github.com/Prashant-thakur77/recount/blob/60f65bb9ff10290cd7c5ff57bf3d712d8950f6fb/evals/NEGATIVE_RESULTS.md), [`evals/results/e1.json`](https://github.com/Prashant-thakur77/recount/blob/60f65bb9ff10290cd7c5ff57bf3d712d8950f6fb/evals/results/e1.json)). The `benefit-delta` job ([PR #36](https://github.com/Prashant-thakur77/recount/pull/36)) enforces the rule: replaying the shelter fix gives 2,656 households up and 0 down, and the same replay run backwards reports 2,656 decreases and exits 1 ([`evidence/runs/T-025/delta-pr24.md`](https://github.com/Prashant-thakur77/recount/blob/edfed969edc86d868d2cbb0cb8cc760cb04cf462/evidence/runs/T-025/delta-pr24.md)).

## Cite or it didn't happen

Every parameter, rounding rule and golden case names its source document, table or section, URL and retrieval date. Values come from the document, never from memory.

Example: each line of the engine's explanation carries a 7 CFR 273 paragraph id and the verbatim text from `regs/registry.yaml`, which is fetched from eCFR and checksummed ([PR #8](https://github.com/Prashant-thakur77/recount/pull/8), criterion 5). The `params-sources` check in [PR #47](https://github.com/Prashant-thakur77/recount/pull/47) fails `make verify` when a parameter section names a source that isn't listed, when a source file's sha256 doesn't match its record, or when a regulatory constant's quote differs from the registry by even a doubled space ([`evidence/runs/T-006/review.md`](https://github.com/Prashant-thakur77/recount/blob/60f65bb9ff10290cd7c5ff57bf3d712d8950f6fb/evidence/runs/T-006/review.md)).

## Two engines, never one PR

`engine/` (Python) and `reference/` (TypeScript) are never changed in the same pull request. The reference only stays independent if nobody edits it to agree with the engine.

Example: the shelter rounding fix went into the engine in [PR #24](https://github.com/Prashant-thakur77/recount/pull/24) and into the reference in [PR #26](https://github.com/Prashant-thakur77/recount/pull/26). On PR #24 alone, `engine-vs-reference` and the reference golden test stay red, which is the gate working ([`evidence/runs/T-012/review.md`](https://github.com/Prashant-thakur77/recount/blob/60f65bb9ff10290cd7c5ff57bf3d712d8950f6fb/evidence/runs/T-012/review.md)). On PR #26 the two engines agree on all 10,138 compared households ([`evidence/runs/T-012b/red-green.md`](https://github.com/Prashant-thakur77/recount/blob/60f65bb9ff10290cd7c5ff57bf3d712d8950f6fb/evidence/runs/T-012b/red-green.md)).

## Integer cents

Money is an integer number of cents everywhere. Percentages stay exact fractions until a named rounding rule, which quotes the regulation, rounds them.

Example: the `no-float-money` check in [PR #47](https://github.com/Prashant-thakur77/recount/pull/47) scans the engine, `lookback/` and `api/` with no exemptions. On its first run it found one float, a 0.6 probability in `lookback/history.py`. It is now `Fraction(3, 5)`, and the published issuance history for seed 20240930 still hashes to the same value ([`evidence/runs/T-006/review.md`](https://github.com/Prashant-thakur77/recount/blob/60f65bb9ff10290cd7c5ff57bf3d712d8950f6fb/evidence/runs/T-006/review.md)).

## No adverse tools

No function or code path an agent can reach may create a debt, reduce an issued benefit or close a case. Remedies are favour-only, inside the restoration window and never above the reference engine's amount. Over-paid cases go to a person with no action.

Example: the lookback for appeal A-001 replayed 531,379 determinations and reports 0 adverse actions and 0 envelope refusals ([`evidence/runs/A-001/lookback.json`](https://github.com/Prashant-thakur77/recount/blob/60f65bb9ff10290cd7c5ff57bf3d712d8950f6fb/evidence/runs/A-001/lookback.json)). The `no-adverse-tools` check ([PR #47](https://github.com/Prashant-thakur77/recount/pull/47)) fails on any function named for an adverse action, in either word order (`reduce_benefit`, `benefit_reduction`). The factory runner refuses every merge before running a command, and the agent's `git` and `gh` are wrappers that apply the same guard ([PR #41](https://github.com/Prashant-thakur77/recount/pull/41)).

## Constructed means labelled

No real personal information. Every constructed record says `CONSTRUCTED` on line 1, and the QC records stay de-identified public-use data.

Example: [`data/appeals/A-001.md`](https://github.com/Prashant-thakur77/recount/blob/60f65bb9ff10290cd7c5ff57bf3d712d8950f6fb/data/appeals/A-001.md) opens with "CONSTRUCTED: modelled on the public format of SNAP fair-hearing decisions and on one de-identified QC FY2024 record". The `constructed-label` check enforces it, and Qodo's first review showed that a label like `NOT_CONSTRUCTED` passed the first version; line 1 must now open with the word itself ([`evidence/runs/T-001/review.md`](https://github.com/Prashant-thakur77/recount/blob/60f65bb9ff10290cd7c5ff57bf3d712d8950f6fb/evidence/runs/T-001/review.md), finding 7).

## Evidence, not claims

Every number in the README, posts and docs comes from a committed result file. Targets are declared before an eval runs, and at least one negative result is published. A finding that can't be fixed is listed with the reason, never quietly dismissed.

Example: the E1 targets were committed before the eval code existed ([`evals/TARGETS.md`](https://github.com/Prashant-thakur77/recount/blob/60f65bb9ff10290cd7c5ff57bf3d712d8950f6fb/evals/TARGETS.md)), and the first run missed the 95% exact-match target at 91.72%, which is published ([`evals/NEGATIVE_RESULTS.md`](https://github.com/Prashant-thakur77/recount/blob/60f65bb9ff10290cd7c5ff57bf3d712d8950f6fb/evals/NEGATIVE_RESULTS.md)). Each ticket keeps its record in `evidence/runs/<ticket>/`: the investigation, every review loop, CI links and outputs.

## The quality gate

Before a change is committed and again on the pull request: run Qodo's review with the ticket's criteria as context, fix every valid High or Medium finding, list Low findings for the maintainer, rerun until met, and on the PR confirm the latest review covers the head commit. If two loops pass without progress, stop, report NOT DONE and add `needs-human`.

Example: on T-025, local loops 6 and 7 kept repeating one stored finding about workflow code that had already been rewritten. The loop stopped there and the finding is listed for the maintainer with the reason ([`evidence/runs/T-025/review.md`](https://github.com/Prashant-thakur77/recount/blob/edfed969edc86d868d2cbb0cb8cc760cb04cf462/evidence/runs/T-025/review.md)). On the engine, one informational finding was left unchanged and listed in the PR ([PR #8](https://github.com/Prashant-thakur77/recount/pull/8), [`evidence/runs/T-004/review.md`](https://github.com/Prashant-thakur77/recount/blob/60f65bb9ff10290cd7c5ff57bf3d712d8950f6fb/evidence/runs/T-004/review.md)).

## A person merges

Agents and the factory runner open pull requests. Only the maintainer merges, and branch protection on `main` requires a PR and the `lint-types`, `unit` and `invariants` checks ([`evidence/runs/T-001/branch-protection.json`](https://github.com/Prashant-thakur77/recount/blob/60f65bb9ff10290cd7c5ff57bf3d712d8950f6fb/evidence/runs/T-001/branch-protection.json)).
