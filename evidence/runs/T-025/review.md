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

## PR review on #36 (Qodo, head `a0bb81e`) and local loops 4 to 7

The base branch moved while this PR was open (the stack below it was merged down into `t/25-reference-shelter-rounding`). Loop 4 compared the old branch with the new base, so it reported the base's own new commits as removals (11 findings, all about files this PR never touched). `origin/t/25-reference-shelter-rounding` was merged into this branch (`1de116c`) and the loop was rerun.

| Loop | Result | Trace |
|---|---|---|
| 4 | invalid: the base had moved, 11 findings about the base's own commits | not recorded (run against a stale merge) |
| 5 | 5 new, 11 resolved (after the merge) | `80fac0ad69d9624d903610f24f8ab56c` |
| 6 | 1 new, 1 still open (stale), 4 resolved | `0960955429705fd16684008df4707377` |
| 7 | 0 new, 1 resolved, 1 still open (the stale bootstrap finding). The summary asked to compare `continue-on-error` values directly, which was then done (test) | `d2632bdc94e5b948e816595d25eab2b2` |

| Finding | Where found | Fix |
|---|---|---|
| Code examples can waive benefit cuts (closing fence longer than the opening one) | PR review | Fences close with the same character at least as many times (test) |
| Quoted issue links can approve reductions (multi-backtick spans, indented fences) | loop 5 | Code spans of any backtick length and fences indented up to three spaces are ignored (tests) |
| Stuck engines delay the reduction gate | PR review | 1,200 s timeout on each engine subprocess; a timeout becomes the failure report (test) |
| Reusable checks can be silently replaced | PR review | A job's `uses`, `with` and `secrets` count as job settings (test) |
| Comparison crashes leave a green proof card | PR review | A report that was asked for but never written raises the card to SUPERVISED with the reason (test); `ci.yml`'s engine-vs-reference job stays the gate |
| Evidence edits skip human review | loop 5 | `evidence/` is no longer Hands-off (test) |
| Reordered rollback steps escape the gate | loop 5 | An existing step moved earlier counts as weakening; new steps may go anywhere (test) |
| Mutable actions evade the workflow gate | loop 5 | An action that was pinned to a commit SHA and no longer is counts as weakening; SHA to SHA re-pins do not (test) |
| Bootstrap code can read the job token | PR review, loops 5 to 7 | The token step now runs first and only runs the base's own `factory/github.py`. While the base has none (this PR only), the context comes from the event payload with no token: labels unknown, so no label can excuse a reduction and the author counts as an agent. Loops 6 and 7 still list the finding with its old wording ("extracts the PR head's factory/ directory, then runs its factory.github module with GH_TOKEN"), which no longer matches the workflow |
| Checks can pass after failures are ignored (`${{ false }}`) | loop 6 | Any `continue-on-error` that is not certainly off counts as possibly on (tests) |

PR review findings left as decisions for the maintainer:

- **Pull requests can fake the reduction gate** (the `pull_request` workflow file comes from the PR). Inherent to `pull_request` workflows. Covered by the `.github/workflows/**` guard, the weakening check, and branch protection. Running the gate from `pull_request_target` or a repository ruleset's required workflow would close it; that is a repository setting, so it is your call.
- **Proof cards can show forged pass rates** (engine-vs-reference and E1 run the PR's code). The card's numbers are information; the gates for them are `ci.yml`'s `engine-vs-reference` and `qc-fidelity` jobs. Any PR that changes those producers is SUPERVISED by the path rule.
- **Edited golden answers can appear correct**. Golden on the card uses the head's golden file on purpose, so a corrected expected value (as in PR #24's G04) shows as passing. A change to `data/golden/households.yaml` is SUPERVISED by the path rule, so a person always sees it.

Loops 6 and 7 made no progress on the one open finding, which is stale, so the loop stopped there (AGENTS.md: two loops without progress). It is listed here, not dismissed.

## Result

After merging the moved base: lint, mypy, 493 Python tests (99 in `tests/factory`) plus 32 vitest, and `make verify` pass.

## PR review (Review Resolver on #36)

Read with `qodo read pr-review-session findings` (review of `b63ffce`, stale against the head `eb0d2f5`). Nothing was dismissed or marked implemented; each finding below is judged against the code, and a fresh `/review` was requested after the push.

| Finding | Level | Judgement | What changed |
|---|---|---|---|
| Pull requests can fake the reduction gate (`pull_request` runs the PR's own workflow file) | action_required | Valid. Only repository settings close it fully (needs-human below) | Hardened in code: the gate code, corpus, golden answers and harness come from the base checkout; the card now flags any change to the gates (`factory/`, `ci.yml`, `benefit-delta.yml`, `repro-first.yml`) as "changes the gates that judge pull requests", and a bootstrap run (base without a gate) is marked SUPERVISED as "not independent evidence"; the workflow names the limit |
| Proof cards can show forged pass rates (compare and E1 came from the PR's scripts) | remediation_recommended | Valid, fixed | The benefit-delta harness (base code) now computes both: E1's exact-match rate from the head engine's outcomes against FSBEN (same rule as E1: 44,275 compared, 96.3704%), and engine vs reference by running the PR's `reference/` CLI on the trusted golden and seeded records and comparing in the harness (10,138 compared, 0 disagreements). The PR-head worktree step is gone. A reference that cannot run is reported and raises the card to SUPERVISED (tests) |
| Edited golden answers can appear correct | remediation_recommended | Valid, fixed | The head engine is judged against the base branch's golden answers; any case whose answers the PR adds, removes or changes is listed in the delta comment and raises the card to SUPERVISED ("changes hand-worked golden answers") (tests) |

Also in this push: `changed_paths` and the workflow listing use `git -z`, so a non-ASCII path (for example under `evals/answer_keys/`) is matched as itself instead of as a quoted string (test). Names in `factory/` were checked against `tools/verify/invariants.py` from #47 (`ADVERSE_NAME`, `ADVERSE_NOUN_NAME`): no function or class name matches; one test name that described a benefit decrease was renamed.

### needs-human: repository settings only the owner can change

1. **Required checks on `main`.** Settings → Branches → the `main` protection rule → "Require status checks to pass": add `benefit-delta` and `repro-first` next to `lint-types`, `unit` and `invariants`. Without this, a red gate does not block a merge.
2. **Workflow source the PR cannot edit.** Once both workflows are on `main`, switch their trigger from `pull_request` to `pull_request_target`. GitHub then takes the workflow file and gate from `main`, so a PR cannot rewrite the check that judges it. The jobs already check out the base, never hand PR code a token, and post from a separate job, which is what `pull_request_target` needs; it is still the owner's decision because that trigger runs with the base repository's permissions. (An organization ruleset "Require workflows to pass" is the alternative; it needs the repository to move to an organization.)
3. Optional: "Require review from Code Owners" with a `CODEOWNERS` entry for `.github/workflows/` and `factory/`, so gate changes always get the owner's review.
