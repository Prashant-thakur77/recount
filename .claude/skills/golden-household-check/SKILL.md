---
name: golden-household-check
description: Use before committing, pushing or opening a pull request for any change that touches engine/, reference/ or engine/params/ (including fiscal-year parameter files). Runs the repository invariants, the Python and TypeScript golden households and the engine-vs-reference diff on the seeded corpus, and saves evidence/runs/<ticket>/golden.json. Pass means 100% exact golden results and 0 disagreements.
---

# Golden household check

Recount has two independent engines (`engine/` in Python, `reference/` in TypeScript) and a set of golden households with cited sources (`data/golden/households.yaml`). This skill proves a change keeps every golden household exact in both engines and keeps the two engines in agreement. It is SPEC section 8.2.

## When

Any change touching `engine/`, `reference/` or `engine/params/`. Run it on the final state of the change, before the pull request, and again after any fix to review findings.

## Inputs

- **Ticket id**, for example `T-034`. The evidence goes to `evidence/runs/<ticket>/golden.json`.
- **Fiscal year(s)** the change touches (`--fiscal-year 2027`). Any changed `engine/params/fy<YEAR>.json` is added automatically. Recorded as `fiscal_years_changed` (`null` when neither is known).
- **Base**: the branch the pull request targets (`--base origin/main`, or `TICKET=T-034 BASE=<ref> make golden`). The changed files, untracked new files included, are listed against it, and those under a guarded path (`engine/`, `reference/`, `lookback/`, `api/auth/`, `.github/workflows/`, `evals/answer_keys/`) are listed as `guarded_files`. Without a base they are recorded as `null` (unknown); a base that cannot be resolved, or that is not a plain git ref, fails the check.

A change that touches both `engine/` and `reference/` against that base is a stop-and-ask (AGENTS.md rule 4: the two engines never change in the same pull request). Give the pull request's own target as the base, not an older branch further down the stack.

Pass `--fiscal-year` for every year whose results the change can move. Engine code (not a parameter file) moves every year it calculates: name them all, and run the `qc-fidelity` skill for FY2024.

What each fiscal year gets: every `engine/params/fy*.json` is schema-validated (`fiscal_years_with_parameters`), but only the years some golden household or corpus record calculates (`fiscal_years_calculated`; today FY2027 only) are covered by the golden and engine-vs-reference steps. A changed year that nothing calculates is a stop-and-ask: add sourced golden cases, and run the `qc-fidelity` skill for FY2024.

## Run it

One command runs every step and writes the JSON (`TICKET=T-034 BASE=origin/main make golden` does the same; pass the values through the environment, as here, because make expands anything given on its own command line):

```bash
unset VIRTUAL_ENV
uv run --frozen python -m tools.skills.golden_check --ticket T-034 --base origin/main
```

It always runs all steps, even after a failure, so the evidence is complete. Exit status: `0` pass, `1` fail, `2` stop and ask the maintainer.

## Steps (what the command runs)

1. `make verify`: repository invariants (no attribution lines, constructed data labelled, AGENTS.md rules intact, every registry excerpt matches its eCFR source). The command also runs `python -m tools.params.validate engine/params/fy2027.json engine/params/fy2024.json`, the schema check that every parameter carries its `source`.
2. Python golden: `uv run --frozen pytest engine/tests/test_engine_golden.py`. Every case must cite a source and match its expected allotment to the cent.
3. TS golden: `cd reference && npx vitest run test/golden.test.ts`.
4. Engine vs reference: `make compare` (golden households plus the seeded 10,000-household corpus, `SEED=20270 COUNT=10000`).
5. Save `evidence/runs/<ticket>/golden.json`.

To run a step by hand, use the command above exactly; do not change the seed or the corpus size to make a result go away.

## golden.json

```json
{
  "skill": "golden-household-check",
  "ticket": "T-034",
  "git_head": "<sha>",
  "inputs": {"fiscal_years_changed": [2027], "fiscal_years_with_parameters": [2024, 2027],
             "fiscal_years_calculated": [2027], "base": "origin/main",
             "changed_files": ["..."], "guarded_files": ["..."], "touches_guarded_paths": true},
  "steps": [{"name": "verify", "command": "make -s verify", "exit_code": 0, "seconds": 0.2, "output_tail": "..."}],
  "python_golden": {"passed": 37, "failed": 0, "skipped": 0, "failures": []},
  "ts_golden": {"passed": 19, "failed": 0, "skipped": 0, "failures": []},
  "engine_vs_reference": {"compared": 10138, "agree": 10138, "disagree": 0, "first_disagreements": []},
  "stop_and_ask": [],
  "failures": [],
  "pass": true
}
```

## Stop and ask the maintainer when

- a parameter has no source (the parameter validation fails), or
- a golden case has no source URL, document or retrieved date (`test_every_case_cites_a_source_and_shows_its_working` fails), or
- the engine and the reference disagree on any household (AGENTS.md: never edit one engine to agree with the other in the same pull request; rule 4), or
- the change touches a fiscal year that no golden household or corpus record calculates.

Do not add a source from memory, and do not change an expected golden value to make a test pass (AGENTS.md rule 3 and process rule 5).

## Pass

- every step exits 0;
- Python golden and TS golden: 100% exact (0 failed, 0 skipped or expected failures, more than 0 passed);
- engine vs reference: 0 disagreements;
- `stop_and_ask` is empty.

Put the `python_golden`, `ts_golden` and `engine_vs_reference` lines from the command's output in the pull request's proof card.
