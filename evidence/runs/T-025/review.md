# T-025 local Qodo review (quality gate)

Ticket: https://github.com/Prashant-thakur77/recount/issues/31
Command: `qodo review --base origin/t/25-reference-shelter-rounding --ticket <ticket> --context-file <decisions and notes> --extended`

| Loop | Result | Trace |
|---|---|---|
| 1 | 8 new: 3 action_required, 5 remediation_recommended | `38b2f69c69aa5e93626e7e663202a073` |
| 2 | 0 new, 7 resolved, 1 still open (this file did not exist yet) | `3fb8d23400bbf034aa507d2a2a656101` |
| 3 | clean: 0 new, 0 open, 1 resolved | `236e6a77884abea0146b7f7e26ddd375` |

## Loop 1 findings and fixes

| Finding | Severity | Fix |
|---|---|---|
| A pull request can forge a passing gate: the workflow ran `factory/` from the PR head | action_required | The job checks out the base commit and runs the base branch's `factory/`, corpus, QC mapping and golden data. The PR contributes only `engine/` and `regs/`, read from git objects. While the base has no `factory/` (this PR only), the PR's copy is used once with a workflow warning |
| PR code can obtain a write-capable token | action_required | `persist-credentials: false`; the token is only in the step that reads the PR context, before any PR code runs. Comments are posted by a separate `comments` job (`pull-requests: write`) that never checks out the PR and posts the markdown passed through job outputs. The engine subprocess gets a scrubbed environment (test) |
| Workflow edits can silently skip checks (`env`, `with.ref`) | action_required | A changed step `with`, `env`, `working-directory`, `shell`, `timeout-minutes`, a changed job `env`, `defaults`, `strategy`, `container`, `services`, `timeout-minutes`, `runs-on`, `needs`, and a changed workflow-level `env` or `defaults` all count as weakening (tests) |
| Delta comment is not posted when the run crashes | remediation_recommended | Every failure (missing QC file, bad commit, engine crash) writes a failing report and markdown that is posted; the delta step runs even if the download failed (test) |
| A missing delta looks merely supervised | remediation_recommended | A missing or failed delta report is BLOCKED (test) |
| Harmless trigger edits block authors (`pull_request:` vs `pull_request: {}`) | remediation_recommended | Trigger forms are normalised before comparing (test) |
| Fork pull requests cannot post reports | remediation_recommended | The comments job is skipped for forks (their token is read-only); the reports stay in the job summary |
| Quality-gate record missing from evidence | remediation_recommended | This file |

## After the gate

`5705c08` hardens the bootstrap after T-026's review found the same pattern there: `tar --skip-old-files`, so a bootstrap never replaces a gate file the base already has. It is reviewed as part of T-026's base (`evidence/runs/T-026/review.md`).

## Accepted residual risk (for the maintainer)

The PR's engine and its engine-vs-reference and E1 numbers run on the same runner as the later proof-card step. A deliberately malicious engine change could tamper with that runner. No token is present there, `engine/**` stays a guarded path that needs a human, and the comments job runs on a fresh runner.

## Result

Lint, mypy, 449 Python tests (83 in `tests/factory`) plus 32 vitest, and `make verify` pass.
