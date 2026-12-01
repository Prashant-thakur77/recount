# T-037 investigation (Codebase Wisdom)

Ticket: https://github.com/Prashant-thakur77/recount/issues/30
Tools: Qodo CLI 2.9.1 read tools (`codebase list-prs`, `codebase grep`), run before any change, on `t/29-factory-runner` (this ticket's branch `t/30-factory-diagram` starts there), plus the workflow files read directly.

## What exists, and so what the diagram may show as real

| Stage | Implemented by |
|---|---|
| Ticket | `.github/ISSUE_TEMPLATE/*.yml` |
| Runner, claim, worktree, `needs-human` | `factory/runner.py` (T-035-runner) |
| Codebase Wisdom, local Qodo review | `factory/prompts/implement.md`, `evidence/runs/*/wisdom.md`, `review.md` |
| Red Before Green | `factory/prompts/fix_appeal.md`, AGENTS.md rule 2 |
| Skills | `.claude/skills/` (T-034) |
| Quality gate, human merge | AGENTS.md |
| Pull request | `.github/pull_request_template.md` |
| Qodo PR review | `.pr_agent.toml` |
| Review Resolver | `factory/prompts/resolve_findings.md` |
| CI jobs | `.github/workflows/ci.yml`: `lint-types`, `unit`, `engine-vs-reference`, `invariants`, `e2e` |
| Branch protection | `evidence/runs/T-001/branch-protection.json`: PR required; `lint-types`, `unit`, `invariants` required |
| Deploy and smoke | `.github/workflows/deploy.yml` job `deploy`, `tools/smoke.py` |

## Planned (not in this stack)

- `benefit-delta` (T-025) and `repro-first` (T-026) CI jobs: `codebase grep` finds no such job in `.github/workflows/` on this branch.
- Qodo approval guards on guarded paths (SPEC 8.5): a workspace setting, nothing in the repository yet.
- Lookback (T-023): no `lookback/` package; the `lookback-audit` skill marks its steps not implemented.
