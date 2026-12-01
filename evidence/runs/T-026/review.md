# T-026 local Qodo review (quality gate)

Ticket: https://github.com/Prashant-thakur77/recount/issues/32
Command: `qodo review --base origin/t/31-benefit-delta --ticket <ticket> --context-file <decisions and notes> --extended`. The base is the T-025 branch this PR is stacked on, so only T-026's changes are reviewed.

| Loop | Result | Trace |
|---|---|---|
| 1 | 2 new, both action_required | `32d4f539c48e1be016d1c1c112380980` |
| 2 | 1 new, 2 still open (evidence files were untracked; the bootstrap still let PR files sit next to the token step) | `7d6c77ae28f461c6e3c2316c7a83bb63` |
| 3 | 0 new, 1 resolved, 2 still open (stale, see below). Summary: "the one-file bootstrap preserves the base branch's context reader. Nothing to comment." | `f51124c379994bb2d3e21cbedf009aea` |
| 4 (`--full`) | 0 new, 2 still open (stale). Summary: "I found no remaining merge-blocking issue in the workflow or gate." | `0cb98e6d6a26dbb301c0dccee017fb17` |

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

## Stale findings (for the maintainer)

Loops 3 and 4 made no progress on two stored findings, so the loop stopped there. Both describe code that no longer exists, and the reviewer's own summary on the same runs says nothing blocking remains:

- "Pull requests can steal the job token": it says the bootstrap "archives the PR head's entire `factory/` directory". It now runs after the token step and writes only `factory/repro_first.py` with `git show` (`.github/workflows/repro-first.yml`, steps "Read the PR's linked issues" then "Gate code from the base branch").
- "T-026 quality-gate record is missing": it says no `evidence/runs/T-026/` exists. This file is committed in that directory.

They stay listed here instead of being dismissed. Review Resolver on the PR should confirm they are gone on the head commit.

## Result

Lint, mypy, 472 Python tests (106 in `tests/factory`, 23 of them for repro-first) plus 32 vitest, and `make verify` pass. Sanity check on real history: `sanity.md`.

## PR review (Review Resolver on #42)

Read with `qodo read pr-review-session findings` (review of `f04d4af`, stale against the head `69242fc`). Nothing was dismissed or marked implemented; a fresh `/review` was requested after the push.

| Finding | Level | Judgement | What changed |
|---|---|---|---|
| Pull requests can bypass the new gate (the bootstrap runs the PR's own `repro_first.py`) | action_required | Valid. The bootstrap only happens while the base has no gate, i.e. for the PR that introduces it; only repository settings close it (needs-human below) | Hardened in code: a bootstrap run is marked in the job summary as "not independent evidence; a person must check the red run by hand" (test), the PR context is still read by the base's own code before any PR file is on disk, and the workflow names the limit |
| New tests with non-ASCII names are missed (`git diff` quotes such paths) | remediation_recommended | Valid bug | Red first: `b8610aa` adds `test_a_new_test_with_a_non_ascii_name_is_found`, which failed. Fix: `dbf6b32` reads `git diff -z` and splits on NUL. The same quoting fix went into `factory/autonomy.py` on #36 |

Names in `factory/repro_first.py` were checked against `tools/verify/invariants.py` from #47: no function or class name matches the adverse-name patterns.

### needs-human: repository settings only the owner can change

1. **Required check on `main`.** Settings → Branches → the `main` protection rule → "Require status checks to pass": add `repro-first` (and `benefit-delta`, see T-025).
2. **Workflow source the PR cannot edit.** Once `repro-first.yml` is on `main`, switch its trigger from `pull_request` to `pull_request_target`, so the workflow and gate come from `main` and the bootstrap path can no longer be reached. The job already checks out the base and runs the PR's tests without a token. This is the owner's decision because that trigger runs with the base repository's permissions.
