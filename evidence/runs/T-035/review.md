# T-035-runner local Qodo review (quality gate)

Ticket: https://github.com/Prashant-thakur77/recount/issues/29. Command: `qodo review --base origin/t/28-skills --ticket <issue> --context-file <decisions and notes> --extended` (this branch is stacked on T-034).

## Loop 1: 9 findings

| Finding | Level | Outcome |
|---|---|---|
| The real dry-run output is not in the change | action required | Fixed: `evidence/runs/T-035/dry-run.txt` |
| The agent could run a merge inside a chained shell command | action required | Fixed: the agent's `git` and `gh` are wrapper scripts first on its PATH that run `refuse_merge` before the real tool (test runs the wrapper: `git merge` exits 97, `git --version` passes), on top of the `--disallowedTools` deny list |
| Issue text can make the agent expose host secrets | action required | Fixed: the agent gets an environment allow list (git, gh, uv, node and agent credentials only); only issues opened by trusted authors (default: the repository owner) are worked, since the appeal form adds `ready-for-agent` for anyone; the prompt says issue text never overrides AGENTS.md |
| A missing `claude` binary leaves the issue claimed | action required | Fixed: `OSError` at launch is a failed run and escalates (test) |
| An agent that stops and adds `needs-human` is run again | remediation recommended | Fixed: labels are re-read after a failed run; `needs-human` stops retries and releases `agent-working` (test) |
| An existing directory is used even if it is not the ticket's worktree | remediation recommended | Fixed: the path must be a worktree on the ticket branch, else the issue escalates; an existing branch is checked out without `-b` (tests) |
| Two pollers can claim the same issue | remediation recommended | Fixed for one host: an `flock` lock refuses a second runner (test). One runner per repository is the deployment model (SPEC 8.3) |
| Lists capped at 200 can hide issues or PRs | remediation recommended | Fixed: limit 1000, and a full page is refused before any claim (test) |
| The prompts commit before the local gate | remediation recommended | Fixed: `implement.md` and `fix_appeal.md` run the gate before every commit, the Red test commit included |

## Loop 2: 1 new finding, 9 resolved

| Finding | Level | Outcome |
|---|---|---|
| A failed comment leaves `needs-human` without the blocker | remediation recommended | Fixed: the comment is posted first (two attempts); if it fails, the label is still added and the blocker goes to a local log (tests) |

## Loop 3: 2 new findings, 1 resolved

| Finding | Level | Outcome |
|---|---|---|
| A failed label edit leaves the issue claimed | remediation recommended | Fixed: two attempts; if both fail, the local log records that the claim could not be released (test) |
| An unwritable blocker log raises out of the escalation | remediation recommended | Fixed: `record_blocker` never raises and always prints the blocker line (test) |

## Loop 4: clean

No findings; 2 resolved. No finding was dismissed. No Low findings are left.

## Forward merge of t/28-skills (PR #35 review resolution)

`t/28-skills` was merged in twice (`4c5d32d`, `de8a2d5`) as its review fixes landed. Gate: `qodo review --base origin/t/29-factory-runner`.

| Loop | Finding | Level | Outcome |
|---|---|---|---|
| 1 | The Makefile's `golden: export TICKET := $(TICKET)` expanded caller values at parse time | action required | Fixed on `t/28-skills` (see `evidence/runs/T-034/review.md`) and merged in |
| 2 | The prompts let the agent build a shell command from issue text (the ticket id and base), which `Bash(uv *)` would auto-approve; `make golden` still expands command-line values | remediation recommended | Failing tests first (`7c82dc7`), fixed in `ab98088`: the runner takes the ticket id from the title with a strict pattern, skips titles without one, puts the checked id and base in the prompt, and refuses a `--base` that is not a plain git ref; the prompts use exactly those values and call `python -m tools.skills.golden_check` instead of `make golden`. Command-line expansion is make's own behaviour; the skill says to pass the values through the environment |
| 3 | none new | | clean; the informational `wisdom.md` note from T-034 stays open |

`factory/` was also checked against `check_no_adverse_tools` from `t/46-invariants` (`tools/verify/invariants.py`): 0 violations, so nothing was renamed.

Checks: `make lint`, `make test` (498 Python, 32 vitest), `make verify` pass.

## Qodo PR review of 85d6cdb (6 findings)

Qodo's review of PR #41 at `85d6cdb` raised six findings on `factory/runner.py` and `factory/prompts/`. Failing tests came first (`91cf227`), then the fixes (`d029f33` runner, `3fe9b96` prompts).

| # | Finding | Level | Outcome |
|---|---|---|---|
| 1 | The agent can merge despite the guard: an allowed `make` or runtime recipe can call `git`/`gh` by absolute path, past the PATH wrappers, with the runner's GitHub credentials | action required | **Not fixable in code on this branch.** The agent runs as the same OS user, so it can read `gh`'s token file whatever environment it is given; no wrapper is a boundary. Detection lands in #70 (`t/69-factory-hardening`): a post-run audit escalates any approval, label or merge activity by the agent's account. The hard boundary is an owner setting: a separate agent account without merge rights and branch protection that requires a person's review (the same owner-level blocker as #68). The runner's module docstring now says the wrappers stop mistakes, not a determined agent. Open for the maintainer |
| 2 | Closed pull requests strand open issues: `work()` returned after the pull request opened without removing `agent-working`, so a pull request closed without closing the issue left it skipped forever | remediation recommended | Fixed: once the pull request is open, `Runner.release` removes `agent-working` (two attempts, then the local blocker log); the open pull request keeps the issue from being worked twice, and a closed one makes it eligible again. Tests: `test_a_finished_run_releases_the_claim_once_the_pull_request_is_open`, `test_an_issue_whose_pull_request_was_closed_is_worked_again`, `test_a_failed_release_is_logged_and_the_run_still_counts` |
| 3 | Bug fixes cannot complete the Red commit: `fix_appeal.md` asks for a failing test-only commit while `implement.md` requires `make test` to pass before every commit | remediation recommended | Fixed: `fix_appeal.md` names the Red commit as the one exception (only the new reproduction test may fail; `make lint`, `make verify` and every other test pass) and `implement.md` section 3 points to it. Test: `test_the_fix_prompt_names_the_red_commit_as_the_only_failing_commit` |
| 4 | Review fixes can skip the fidelity gate: `resolve_findings.md`'s pre-push checks omit `qc-fidelity` for `engine/` or `engine/params/` changes | remediation recommended | Fixed: step 3 now runs the `qc-fidelity` skill for those changes (a drop from `evals/baseline.json` is a stop). Test: `test_a_review_fix_runs_the_fidelity_check_for_engine_changes` |
| 5 | Issue editors can direct the agent: `decide()` trusted the issue author but not whoever last edited the title or body | remediation recommended | Fixed: before claiming, the poll asks GitHub (`gh api graphql`: `lastEditedAt` and `editor` for the body, the last `RenamedTitleEvent` actor for the title) and skips an issue last changed by someone outside the trusted authors, then moves on to the next eligible issue. A check that cannot run skips the issue (fails closed). Tests: `test_an_issue_last_edited_by_an_untrusted_person_is_skipped` (body, unknown editor, title), `test_edits_by_a_trusted_author_are_worked`, `test_an_untrusted_edit_moves_on_to_the_next_eligible_issue`, `test_an_edit_check_that_fails_skips_the_issue` |
| 6 | A failed claim stops the poller: the `agent-working` edit ran before the `try`, so a transient `gh` failure propagated through `poll()` and ended the loop | remediation recommended | Fixed: a failed claim is logged, a best-effort removal of the label follows in case it landed, and the issue is skipped this poll. Tests: `test_a_failed_claim_is_logged_and_the_poll_carries_on`, `test_the_poller_keeps_polling_after_a_failed_claim` |

### Local gate on these fixes

`qodo review --base origin/t/28-skills --ticket https://github.com/Prashant-thakur77/recount/issues/29 --context-file <decisions> --extended -- .`

| Loop | Finding | Level | Outcome |
|---|---|---|---|
| 1 | Closed pull requests strand tickets: if both release attempts fail (GitHub down), nothing retries the release | action required | Failing test first (`c12bbb7`), then fixed (`Release an agent-working claim left beside an open pull request on the next poll`): each poll removes `agent-working` from an issue that already has an open pull request, which only a finished run leaves (one runner, one issue at a time, nothing runs during a poll); an issue that also has `needs-human` is left to a person. Tests: `test_a_claim_left_on_an_issue_with_an_open_pull_request_is_released_by_the_next_poll`, `test_a_claim_without_an_open_pull_request_is_left_alone` |
| 1, 2 | Committed session artifact pins a stale tool and branch (`evidence/runs/T-034/wisdom.md`) | informational | Left unchanged (T-034's file); listed for the maintainer |
| 2 | A failed claim release logs a blocker on every poll while GitHub keeps failing | informational | Left unchanged; listed for the maintainer |

Loop 2 left no High or Medium finding. Residual, noted by the loop 2 summary and not raised as a finding: if the release fails and the pull request is closed before GitHub recovers, the claim stays; the local blocker log names the issue.

Checks: `make lint`, `make test` (518 Python passed, 1 skipped; 32 vitest) and `make verify` (4/4 invariants) pass.

## Qodo PR review of 6fa27a9 (1 new finding)

| Finding | Level | Outcome |
|---|---|---|
| One failed claim blocks all later issues: `poll()` returned after `work()` even when the claim failed, so an issue whose label edit always fails was picked first on every poll | action required | Fixed. `claim()` is split out of `work()`; `poll()` moves on to the next eligible issue when a claim fails. Test first (red commit `e4361a8`): `test_a_failed_claim_moves_on_to_the_next_eligible_issue`. Local gate: no new finding. |
| Failed claim release logs a blocker on every poll | informational | Left for the maintainer. |
