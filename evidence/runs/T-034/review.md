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
