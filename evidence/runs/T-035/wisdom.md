# T-035-runner investigation (Codebase Wisdom)

Ticket: https://github.com/Prashant-thakur77/recount/issues/29
Tools: Qodo CLI 2.9.1 read tools (`codebase list-prs`, `codebase grep`), run before any change, on `t/28-skills` (this ticket's branch `t/29-factory-runner` starts there).

## What the tools showed

- `codebase grep "ready-for-agent|agent-working|needs-human|factory/"`: no `factory/` code exists yet. The labels are used by the issue forms (`.github/ISSUE_TEMPLATE/appeal.yml` adds `appeal` and `ready-for-agent`), by AGENTS.md (the quality gate adds `needs-human` after two loops without progress) and by SPEC 8.3 (claim with `agent-working`; retry limit of 2 loops; the runner never merges).
- `codebase list-prs --state open`: every open PR is stacked on the previous one and none targets `main` directly, so GitHub's `closingIssuesReferences` is empty for all of them (it is only filled for PRs into the default branch). Detecting "issue already has an open PR" therefore cannot rely on it alone: the runner also matches the `t/<issue>-` branch prefix and a `Closes #<issue>` line in the PR body.

## Reuse

| Existing piece | Where | How the runner uses it |
|---|---|---|
| Labels | GitHub labels `ready-for-agent`, `agent-working`, `needs-human`, `appeal`, `bug` | Selection, claim, escalation, prompt choice |
| Branch naming | AGENTS.md process rule 1: `t/<issue>-<slug>` | `branch_for()` |
| Quality gate and stop-and-ask list | AGENTS.md | Encoded in `factory/prompts/*.md` |
| Skills | `.claude/skills/` (T-034) | The prompts tell the agent to run `golden-household-check` and `qc-fidelity` |
| PR template | `.github/pull_request_template.md` | The prompts follow its sections |
