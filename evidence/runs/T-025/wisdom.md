# T-025 investigation (Codebase Wisdom)

Ticket: https://github.com/Prashant-thakur77/recount/issues/31
Tools: Qodo CLI read tools (`codebase grep`, `codebase list-prs`) on `t/25-reference-shelter-rounding`.

## What the tools showed

- `codebase grep "reduces-benefit|benefit-delta|repro-first"`: the job is promised in AGENTS.md rules 1 and 2, the appeal and bug issue forms (acceptance criterion "the benefit-delta report is posted") and the PR template's Benefit delta and Proof card placeholders. No code implements it yet.
- `codebase list-prs`: every open PR is stacked; #33 (T-021 ledger) also sits on `t/25-reference-shelter-rounding`. PRs link their ticket as `Closes #N` in the body, which is what the job parses.

## Reuse

| Existing piece | Where | Used for |
|---|---|---|
| QC to household mapping | `evals/e1_qc_fidelity.py` `to_unit` | The QC FY2024 part of the corpus, exactly the units E1 compares |
| Seeded corpus | `tools/corpus.py` `corpus(20270, 10000)` | The FY2027 part, the same seed `make compare` uses |
| Golden households | `data/golden/households.yaml` | The golden part, and the golden count on the proof card |
| Engine vs reference | `tools/compare_engines.py --out` | Disagreements on the proof card |
| E1 and its floor | `evals/e1_qc_fidelity.py --out`, `evals/baseline.json` | QC fidelity on the proof card |
| Pinned actions | `.github/workflows/ci.yml` | The same three action SHAs |

## Real history to check against

PR #24 (T-012) changed the excess shelter rounding: replaying its merge-base and head gives 2,656 units up, 0 down (see `delta-pr24.md`). Replaying it backwards gives 2,656 down and the job fails.
