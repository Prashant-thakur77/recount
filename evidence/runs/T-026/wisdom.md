# T-026 investigation (Codebase Wisdom)

Ticket: https://github.com/Prashant-thakur77/recount/issues/32
Tools: Qodo CLI read tools (`codebase grep`, `codebase list-prs`), plus `git show --stat` on the red commits.

## What the tools showed

- `codebase grep "repro-first"`: promised in AGENTS.md rule 2 ("will enforce this once it lands (T-026)") and SPEC 8.7. Until now the maintainer checked the red CI run by hand, as recorded in `evidence/runs/T-012/red-green.md` and `evidence/runs/T-012b/red-green.md`.
- Both real fix PRs pushed the failing test as its own commit first: `8105dff` adds only `engine/tests/test_engine_shelter_rounding.py` (PR #24, issue #23 labelled `bug`), `b9ce75a` adds only `reference/test/shelter.test.ts` (PR #26, issue #25 labelled `bug`).

## Reuse

| Existing piece | Where | Used for |
|---|---|---|
| Linked issues and labels | `factory/github.py` (T-025) | Whether the PR is a bug or appeal fix |
| Trusted-gate workflow layout | `.github/workflows/benefit-delta.yml` (T-025) | Base checkout, no token while PR code runs, same action SHAs |
| Test layout | `pyproject.toml` (pytest, importlib mode), `reference/package.json` (vitest) | How each new test file is run on the merge-base |
