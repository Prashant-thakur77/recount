# T-034 local Qodo review (quality gate)

Ticket: https://github.com/Prashant-thakur77/recount/issues/28. Command: `qodo review --base origin/t/25-reference-shelter-rounding --ticket <issue> --context-file <decisions and notes> --extended`.

## Loop 1: 4 findings

| Finding | Level | Outcome |
|---|---|---|
| `make golden` drops the changed files (no base; an unresolvable base gave an empty list) | remediation recommended | Fixed: `make golden` forwards `BASE` (default `origin/main`); changed files are `null` without a base, and an unresolvable base fails the check (tests) |
| An engine disagreement exits 1, not stop-and-ask as the skill says | remediation recommended | Fixed: a disagreement is added to `stop_and_ask` (exit 2) and still fails (test) |
| `--fiscal-year` is recorded but changes nothing | informational | Fixed: recorded as `fiscal_years_changed`, with `fiscal_years_checked` listing every year the steps actually check |
| `wisdom.md` names the base branch and commit, not this PR's | informational | Kept: AGENTS.md process rule 2 requires the Codebase Wisdom result in this folder, and the investigation runs on the base before any change. Wording now says so |

## Loop 2: 2 new findings, 1 still open

| Finding | Level | Outcome |
|---|---|---|
| Evidence can pass without naming the commit it checked | remediation recommended | Fixed: an unreadable HEAD records `git_head: null` and fails (test) |
| Omitting `--fiscal-year` records every year as changed | informational | Fixed: `null` when not given |
| `wisdom.md` (from loop 1) | informational | Kept, as above |

## Loop 3: clean

0 new findings; 2 resolved; the informational `wisdom.md` note stays open for the maintainer (reason above). No action-required or remediation-recommended finding remains. No finding was dismissed.

## Low / informational findings left for the maintainer

- `wisdom.md` records the base branch and commit it investigated (by design).

## Pull request review (Qodo on PR #35, review of `286a006`)

Read with `qodo read pr-review-session findings --pr-url https://github.com/Prashant-thakur77/recount/pull/35 --json`: 7 remediation recommended, 1 informational. Every finding was judged valid. Failing tests first (`ced82db`), then the fix (`3c395fa`). Nothing was dismissed or marked implemented through the tool; Qodo's next review of the head commit decides each finding's state.

| Finding | Level | Valid? | Outcome |
|---|---|---|---|
| Evidence overstates fiscal-year coverage | remediation recommended | Yes: all 18 golden cases and the corpus are FY2027 | `fiscal_years_checked` replaced by `fiscal_years_with_parameters` (schema-validated), `fiscal_years_calculated` (what golden and the corpus compute) and `fiscal_years_changed` (given years plus changed parameter files). A changed year nothing calculates is a stop-and-ask |
| Workflow or auth changes are recorded as unguarded | remediation recommended | Yes | Guarded prefixes now follow SPEC 8.5: `engine/`, `reference/`, `lookback/`, `api/auth/`, `.github/workflows/`, `evals/answer_keys/`; `guarded_files` lists the matches |
| New files not yet committed are left out of the evidence | remediation recommended | Yes | Changed files include `git ls-files --others --exclude-standard` |
| Golden checks pass with skipped cases | remediation recommended | Yes | Skipped, xfailed and xpassed pytest cases and pending or todo vitest cases fail the check |
| A new fiscal-year file is never checked or tabled | remediation recommended | Yes | `golden_check` and `fy_tables` discover every `engine/params/fy*.json`; no parameter files is a failure |
| Untrusted check inputs can run commands (Makefile) | remediation recommended | Yes | The Makefile never names `TICKET` or `BASE` in make syntax; the `golden` recipe reads them only in the shell, quoted (`"$$TICKET"`, `"$${BASE:-origin/main}"`); `--base` must be a plain git ref (no leading dash, whitespace or shell syntax). Make expands values given on its own command line before any Makefile logic, so the skill says to pass them through the environment (`TICKET=T-034 make golden`) |
| Valid parameters can break table checks | remediation recommended | Yes: the schema makes `applies_from_size_6` optional | `fy_tables` reads it with `.get` |
| QC results omit most mismatch records | informational | Yes | The qc-fidelity skill now says `e1.json` holds counts by cause and up to three examples per cause |

Tests: 22 new or changed failing tests in `ced82db` (stop-and-ask on an uncovered year, discovery of a new year in both tools, six guarded paths, untracked files, four skip forms, four unsafe refs, the Makefile recipe, the optional note), all passing after `3c395fa`.

Local gate on the fix (`qodo review --base origin/t/28-skills`, and on the forward merge into `t/29-factory-runner`):

| Loop | Finding | Level | Outcome |
|---|---|---|---|
| 1 | none new | | clean |
| 2 (merge gate) | `golden: export TICKET := $(TICKET)` expanded caller values at parse time for every target, so `$(shell ...)` in a value ran even for `make help` | action required | Real, and introduced by the first Makefile fix. Failing tests first (`930058a`), fixed in `d044996`: no make-level reference, assignment or export of either name remains |
| 3 | the hostile-value test ran only `make help`, not the golden recipe | remediation recommended | Fixed: the test also runs `make -n golden`, which expands every make reference in the recipe; putting `$(TICKET)` back in the recipe makes it fail |
| 4 | none new | | clean |

The informational `wisdom.md` note stays open throughout (reason above).

Checks: `make lint`, `make test` (438 Python, 32 vitest), `make verify` pass. A real `golden_check --ticket T-034 --base origin/t/25-reference-shelter-rounding` passes again (`golden.json`).

Separately, `factory/` on `t/29-factory-runner` and `t/30-factory-diagram` was checked against `check_no_adverse_tools` from `t/46-invariants` (`tools/verify/invariants.py`): 0 violations over 41 function and class names, so nothing was renamed.

## Pull request review (Qodo on PR #35, review of `131ae0c`)

| Finding | Level | Outcome |
|---|---|---|
| New year tables can show the wrong year: `fy2028.json` that still says `fiscal_year: 2027` rendered a second FY2027 section | remediation recommended | Fixed. `fy_tables.render()` refuses a file whose `fiscal_year` differs from its name, as the engine's loader does; `--check` and the generator exit 1 with the reason. Test first: `test_a_year_file_whose_contents_name_another_year_is_refused` |
| Failed checks leave no golden evidence: listing the calculated years raised on malformed parameters before `golden.json` was written | remediation recommended | Fixed. The error is recorded as a failure, `fiscal_years_calculated` is `null` (unknown, not empty) and the evidence is written. Test first: `test_a_failure_listing_the_calculated_years_still_writes_the_evidence` |

Checks: `pytest tests/skills` (78 pass), `ruff check`, `ruff format --check`, `mypy tools/skills` pass.

Review of `5e54f05`: both findings above resolved; one new finding.

| Finding | Level | Outcome |
|---|---|---|
| A Vitest report (`reference/.vitest/json/output.json`) was committed under `reference/` with the fresh-session rerun | action required | Fixed. The file is removed and `.vitest/` is ignored; the pull request no longer changes anything under `reference/` against its base. |
