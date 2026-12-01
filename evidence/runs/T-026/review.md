# T-026 local Qodo review (quality gate)

Ticket: https://github.com/Prashant-thakur77/recount/issues/32
Command: `qodo review --base origin/t/31-benefit-delta --ticket <ticket> --context-file <decisions and notes> --extended`. The base is the T-025 branch this PR is stacked on, so only T-026's changes are reviewed.

| Loop | Result | Trace |
|---|---|---|
| 1 | 2 new, both action_required | `32d4f539c48e1be016d1c1c112380980` |
| 2 | 1 new, 2 still open (evidence files were untracked; the bootstrap still let PR files sit next to the token step) | `7d6c77ae28f461c6e3c2316c7a83bb63` |

## Loop 1 findings and fixes

| Finding | Severity | Fix |
|---|---|---|
| Pull requests can steal the job token: the bootstrap copied the PR's whole `factory/`, which could replace `factory/github.py` before it runs with `GH_TOKEN` | action_required | The bootstrap extracts with `tar --skip-old-files`, so it only adds gate files the base lacks; the base's `factory/github.py` reads the PR context. The same hardening went into `benefit-delta.yml` on the T-025 branch (`5705c08`). The token in that step is read-only (`contents`, `pull-requests`, `issues: read`) |
| T-026 quality-gate record is missing | action_required | This file, plus `wisdom.md` and `sanity.md` |

## Loop 2 findings and fixes

| Finding | Severity | Fix |
|---|---|---|
| Pull requests can steal the job token (still open): skipping existing files does not stop a PR-added file from changing what the token step imports | action_required | The PR context is now read before any file from the PR is on disk, by the base's `factory/github.py`. The bootstrap then writes only `factory/repro_first.py` with `git show`, and only when the base lacks it |
| T-026 quality-gate record is missing (still open) | action_required | The evidence files are committed |
| Gate record never shows a passing run | remediation_recommended | Each loop is recorded in the table above, including the final one |

## Result

Lint, mypy, 472 Python tests (106 in `tests/factory`, 23 of them for repro-first) plus 32 vitest, and `make verify` pass. Sanity check on real history: `sanity.md`.
