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
