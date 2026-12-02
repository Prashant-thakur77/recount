# T-027 local Qodo review (quality gate)

Ticket: https://github.com/Prashant-thakur77/recount/issues/39

Command (each loop): `qodo review --base origin/t/25-reference-shelter-rounding --ticket <issue> --extended --context-file <decisions> -- . ':(exclude)uv.lock' ':(exclude)evals/results/e2.json'`. `uv.lock` (the oracle dependency group) and the generated `e2.json` are excluded for size; `e2.json` is checked by tests and by `make e2` reproducing it.

## Loops

| Loop | Base reviewed | Result |
|---|---|---|
| 1 | `39c99b6` | 15 new. 1 on E2 (valid), 14 on files this branch does not change |
| 2 | `34ae584` | 6 new, 15 still open. 1 new on E2 (valid); the loop 1 E2 finding re-reported with a stale code quote |
| 3 | `34ae584` | 2 new (informational, both on E2), 15 still open, 6 resolved. Qodo's summary: "the triage re-derivation requires net income as well as allotment ... The previously raised triage and reference-agreement findings no longer match the code in this revision" |
| 4 | `34ae584` | "Nothing to comment." 0 new, 16 still open, 1 resolved (incremental). The open list is the 15 stale base-branch findings, the loop 1 E2 finding with its stale `agrees()` quote, and the informational Python-version finding kept by decision (below). Re-attribution has stopped moving, so per the two-loop rule the local loop ends here and the PR review is the arbiter |

## Why most findings are not about this change

The base branch `t/25-reference-shelter-rounding` moved twice while this ticket was in progress (other tickets merged fixes into it: health check, deploy rollback, E1 baseline gate, schema pairing, Appendix F parsing, calculator UI). The local review diffed the new base against this branch, so those fixes showed up as "removed" here. After each move the base was merged into this branch (merge commits, no force-push). `git diff --stat origin/t/25-reference-shelter-rounding...HEAD` now lists only this ticket's files: `Makefile`, `README.md`, `evals/NEGATIVE_RESULTS.md`, `evals/TARGETS.md`, `evals/disagreements.md`, `evals/e2_oracle.py`, `evals/results/e2.json`, `pyproject.toml`, `tests/evals/test_e2_oracle.py`, `uv.lock`. The 15 findings still listed as open quote code in `api/`, `.github/workflows/`, `infra/`, `engine/params/schema.json`, `evals/e1_qc_fidelity.py`, `tools/params/appendix_f.py` and `web/` that this branch does not change, plus the stale quote of the loop 1 E2 finding: they are stale re-attributions, not open defects in this diff. The PR review is the arbiter.

## Findings on this change and their fixes

| Loop | Finding | Severity | Fix |
|---|---|---|---|
| 1 | Oracle triage can certify wrong arithmetic: `triage()` accepted a mechanism that matched status and allotment but not net income | remediation_recommended | Added `reproduces()`: a re-derivation must also match net income for an eligible household. Used for the engine and oracle reproductions, every candidate mechanism and `rederivation_check`. Test `test_a_mechanism_must_reproduce_the_net_income_not_just_the_allotment`. Still 7,731 of 7,731 rows reproduced and 0 unexplained; 16 rows moved from the single homeless classes into the combined class (their allotment matched by coincidence but their net income needed the rounding switch too). Docs updated from the new `e2.json` |
| 2 | Reference agreement can be understated: engine = reference compares net income too | remediation_recommended | Kept the stricter test (it is the SPEC's and CI's engine = reference check; loosening it would weaken a gate). `e2.json` `agreement_test` now states the test per pair, and `disagreements.md` says so |
| 3 | Engine under-payment filed as a modelling difference | informational | `disagreements.md` now separates "engine arithmetic bugs: none" from the homeless behaviour that can under-pay, says it may be a bug depending on the input contract, and that it is not cleared. Raised as the candidate ticket |
| 3 | `e2.json` records the Python patch version, so byte-identical regeneration needs the same Python | informational | Kept the version (it is useful provenance); the docs now say regeneration is byte-identical with the same Python and oracle versions, both recorded |

Low findings: none on this change.

## Other checks

- Gate (`ruff check`, `ruff format --check`, `mypy`, `pytest`, `tools.verify`): green after every fix; with the oracle group installed, 440 passed and 2 skipped (both need the QC download, unrelated to E2). Without it, the two oracle tests in `tests/evals/test_e2_oracle.py` skip cleanly.
- Without the oracle installed (`uv sync --frozen`), mypy passes, the oracle tests skip and `python -m evals.e2_oracle` exits 2 with "policyengine-us is not installed".
- `make e2` run twice gives byte-identical `evals/results/e2.json`.
- The E2 targets were committed and pushed ("Declare the E2 targets and add the oracle dependency group") before the runner existed.

## PR review round at `353ea18`

| Finding | Severity | Outcome |
|---|---|---|
| State formula checks can pass unchecked: `state_checks()` took `state_formula` from a hand-written set of State codes, not from the oracle | remediation_recommended | Fixed. The set is gone. `state_formula(state)` runs probe households (1 and 2 people, with and without an elderly member, zero and $1,500 earned income) in that State through the oracle with tracing on, and reports a State formula if any State SNAP variable of that State runs, if the minimum allotment differs from the federal one computed from the oracle's own federal parameters, or if the allotment differs from the normal allotment (State add-on or emergency allotment). It flags CA, DC, IA, MD, NJ and WI and none of FL, AK, HI, GU, VI. Tests `test_state_formula_is_observed_in_the_oracle` and `test_a_state_formula_in_a_simulated_state_fails_the_state_check` (both fail on the previous code). `state_checks` output is unchanged, and a full `make e2`-equivalent rerun is byte-identical to the committed `evals/results/e2.json` |
| E2 results file records the Python patch version | informational | Left as decided in loop 3: the version is provenance, and `disagreements.md` already says byte-identical regeneration needs the same Python and oracle versions, both recorded in the file. For the maintainer to decide |

Local review on this round: 0 new findings; the open list is the same stale base-branch and stale-quote set described above.
