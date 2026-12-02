# T-030 investigation (Codebase Wisdom)

Ticket: https://github.com/Prashant-thakur77/recount/issues/53
Tools: Qodo CLI 2.9.1 read tools (`codebase list-prs`) plus the stacked branches checked out locally.

## What the tools showed

- `codebase list-prs` (all states): no merged pull requests; the open stack is based on `t/25-reference-shelter-rounding` (#26). Two open PRs matter here: #57 (T-027, E2) writes `evals/results/e2.json` with a computed `headline` list, and #51 (T-032) renders the reliability page from `evals/results/*.json`.
- The reliability page (`web/src/Reliability.tsx` on `t/48-reliability`) reads `headline` as `{label, value, unit: rate|count|cents|text, target?, met?}`; a string `target` is shown as written. E6 writes the same shape, so the page shows E6 without code changes.

## Reuse

| Existing piece | Where | How E6 uses it |
|---|---|---|
| QC row to household mapping | `evals/e1_qc_fidelity.py` `to_unit()` (T-011) | E6 builds its frame and each unit's facts with the same function, so the LLM sees exactly the facts the engine sees. |
| E1 exclusions and INCONCLUSIVE handling | same file | The E6 frame is E1's compared population (no MFIP, no SSI-CAP standard benefit, no INCONCLUSIVE), limited to the contiguous area. |
| E1 mismatch causes | `cause()` in the same file | Each sampled unit is tagged with its E1 outcome so the result shows how the LLM did on units where the engine and USDA differ. |
| Declared-before-run pattern | `evals/TARGETS.md` E1 section and its commit order | E6 targets, prompt and sample go in one commit before any model call. |

## Risks noted before building

- The engine follows 7 CFR 273.10(e)(1)(ii)(A) for the earned deduction while USDA rounds it down: some units the engine misses are expected (E1: 2.83% of compared units). The prompt states the same State choices the engine applies, so the LLM is judged on the same footing.
- QC values are whole dollars; the prompt writes them in dollars and cents.
