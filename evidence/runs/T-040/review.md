# T-040 local Qodo review (quality gate)

Ticket: https://github.com/Prashant-thakur77/recount/issues/69. Found by the E5/E7 evals (PR #68). Red first: the failing tests were committed and pushed on their own before the fix.

| Loop | Result |
|---|---|
| 1 | 2 new (1 action required, 1 recommended) |
| 2 | 3 new, 1 still open, 1 resolved |

| Finding | Fix |
|---|---|
| Factory agents cannot finish Qodo steps (loop 1) | The prompts now name only the read-only forms: `qodo read codebase ...` for Codebase Wisdom and `qodo read pr-review-session findings` for the Review Resolver. Marking findings implemented or dismissed becomes a proposal the agent writes in `review.md` and the PR, for the maintainer to decide; Qodo's next review re-attributes fixed findings itself. A test checks that every `qodo` command a prompt names is one the agent may run |
| Scripts can bypass the Qodo write guard (loops 1 and 2, left open) | True, and true for the `git` and `gh` wrappers too: the agent can run code (tests, make recipes, `uv run`) that calls a real tool by absolute path, so no command wrapper can be a security boundary against a determined agent. The wrappers stay as protection against mistakes. What changed: after every run the runner asks GitHub whether any approval or label change appeared on any pull request from the branch during the run, and escalates with `needs-human` if so (tests, plus a live check against PR #62). The hard boundary is credentials and server-side rules: run the agent under a separate account that cannot approve, require human review in branch protection, and use Qodo's workflow guards. Those are owner settings, listed in the PR |
| Older pull request activity goes unchecked (loop 2) | Reviews and events are read across every page (`gh api --paginate`); a test checks it |
| Replacing a pull request evades the check (loop 2) | Every pull request from the branch, open or closed, is audited (test with a closed and a replacement PR) |
| A vanished pull request still counts as done (loop 2) | No open pull request at audit time escalates (test) |

Local: all factory tests and the full suite pass; ruff, mypy and verify are clean; the runner's dry run works.

## Qodo PR review of `678355f` (4 findings)

| Finding | Outcome |
|---|---|
| action_required: failed runs leave forge writes unchecked | **Fixed.** `audit_run()` runs after every attempt, finished or not. A write found after a failed attempt escalates at once (no retry) and the comment names both the write and the failure. Test `test_a_failed_run_is_audited_too`. |
| Older branch pull requests escape audit | **Fixed.** The branch's pull requests come from `gh api --paginate repos/<repo>/pulls?state=all&head=<owner>:<branch>`, every page, instead of `gh pr list` (default limit 30). The test checks the listing is paginated and that every pull request it returns is audited. |
| Activity outside a run triggers escalation | **Fixed.** Each attempt has its own window, from its start to its end, widened by 30 seconds on each side for clock difference (attempts are minutes apart). Events after the run ended are not counted (test with a 2999 timestamp). |
| Human reviews can stop a factory run | **Fixed.** Only approvals and label changes made as the account the agent's `gh` acts as (`gh api user`) count. A person acting from another account is never counted (test). A person using the same account as the agent during a run cannot be told apart from the agent; that is escalated, the safe side, and a separate agent account (a maintainer decision) removes the ambiguity. |

## Qodo PR review of `c8fd9e9` (1 finding)

| Finding | Outcome |
|---|---|
| action_required: tickets mentioning merge cannot finish | **Fixed.** `branch_prs()` put the branch name in the `gh api` path, and the no-merge guard refuses any `gh api` argument containing "merge", so a ticket like "T-050 Merge rounding rule" would always be escalated. It now asks `gh pr list --state all --head <branch> --limit 1000` (filtered by GitHub, not a `gh api` call, so the guard is unchanged), and a list that reaches the limit is refused rather than read as complete (test `test_a_branch_list_at_the_limit_is_not_read_as_complete`). A first version listed every pull request in the repository and matched the branch locally; the local review flagged that as slow on large repositories, so it was replaced before pushing. Its next loop noted that a fork's pull request can share the branch name, so only pull requests whose head repository belongs to this repository's owner are audited (the same test includes a fork's #5). The loop after that pointed out the owner comparison was case-sensitive, so a `--repo` typed with other capitals would skip the repository's own pull requests; it is now case-insensitive (test `test_the_repository_owner_matches_whatever_its_capitalisation`). Test `test_a_ticket_whose_branch_says_merge_is_audited_not_escalated` (red on `c8fd9e9`, green now); the test's fake shell now applies the guard before its canned answers, as the real shell does. |

## Qodo PR review of `91ce59d` (1 finding)

| Finding | Outcome |
|---|---|
| action_required: fork pull requests escape the run audit | **Fixed.** The audit ignored a fork's same-named pull request, but the completion check (`pr_for_branch`) still accepted one, so a fork's pull request could count as the agent's work. Both now go through one filter (`_own`): only pull requests whose head repository belongs to this repository's owner count, compared case-insensitively, and the open list is checked against the limit. Tests: `test_a_forks_pull_request_is_never_taken_as_the_agents_work`, `test_the_repositorys_own_pull_request_is_found_beside_a_forks`. |
