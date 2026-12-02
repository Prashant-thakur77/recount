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
