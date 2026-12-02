# T-034 investigation (Codebase Wisdom)

Ticket: https://github.com/Prashant-thakur77/recount/issues/28
Tools: Qodo CLI 2.9.1 read tools (`codebase list-prs`, `codebase grep`), run before any change, on the base branch `t/25-reference-shelter-rounding` at `a559e9c` (this ticket's branch `t/28-skills` starts there).

## What the tools showed

- `codebase list-prs --state open`: PRs #3 to #26 are open and stacked; #26 (T-012b) is the top of the stack at `a559e9c`, so this branch starts there. No merged PR exists yet, so there is no earlier skills change to follow.
- `codebase grep "skills|golden.json|baseline.json|ROUND\."` over `**/*.py`: no skill code exists; the named rounding rules are referenced only from `engine/recount_engine/deductions.py` and `allotment.py` (`ROUND.INCOME_WHOLE_DOLLAR`, `ROUND.NET_30PCT_UP`, `ROUND.ALLOTMENT_DOWN`), all defined in `engine/recount_engine/rules.py`.

## Reuse

| Existing piece | Where | How the skills use it |
|---|---|---|
| Invariants | `make verify` (`tools/verify`) | Step 1 of golden-household-check |
| Parameter validation | `tools/params/validate.py` | Run by the golden script; a failure is a stop-and-ask (a parameter may lack its source) |
| Golden households | `engine/tests/test_engine_golden.py`, `reference/test/golden.test.ts` | Steps 2 and 3; the source test failing is a stop-and-ask |
| Engine vs reference | `make compare` (`tools/compare_engines.py`) | Step 4; its JSON report is parsed for the disagreement count |
| E1 and its baseline | `evals/e1_qc_fidelity.py`, `evals/baseline.json` | qc-fidelity compares `unweighted.exact_match_rate` and the data SHA-256 |
| Parameter files | `engine/params/fy2027.json`, `fy2024.json`, `regulatory.json` | `tools/skills/fy_tables.py` renders every table from them |
| Rule IDs and reasons | `engine/recount_engine/rules.py`, `calculate.py`, `eligibility.py` | Tests check the references name every rule and quote every INCONCLUSIVE reason the engine gives |

## Not present yet

`lookback/`, the ledger, `evals/answer_keys/` and E3 do not exist, so `lookback-audit` is written against the SPEC 6 and 7.2 interface and marks each step not implemented.
