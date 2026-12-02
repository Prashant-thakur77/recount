# T-041 review and runs

## Clean-checkout runs

1. `clean-checkout-1.md`: a fresh agent session, told only to clone `t/67-final-appeal-a022` at `a3a370f` and follow the README. Every documented step passed; it found six gaps (no prerequisites, `npx playwright` directory, no port option, no example request, development mode not said, skipped tests not explained). Those became this ticket (#72).
2. `clean-checkout-2.md`: another fresh session on this branch at `38f9d42`, after the change. Every step passed, including `make browsers`, `make serve PORT=8011`, the README's curl example (ELIGIBLE, 67300 cents, 13 cited lines) and `make serve PORT=abc` being refused. It found four small items; three are fixed in the commit after it: the README now names the answer's fields (`lines`, `rule`) instead of "an explanation", says `make serve` stays in the foreground (second terminal, Ctrl+C), and the port is checked before the UI build. The fourth (`npm ci` in `reference/` reports advisories in the test-only dependency vitest, whose fix is a major upgrade) is left for the maintainer: it is a change to `reference/`, which needs its own pull request.

Not exercised by either run, because the machine already had them: uv downloading Python itself, a cold Chromium download (`--with-deps`), and `make qc-download`.

3. `clean-checkout-3.md`: a third fresh session on the final change at `17e1f37`. Every step passed; the curl answer matched the README field by field (ELIGIBLE, 67300, 13 `lines`, each with its `rule`), and `make serve PORT=abc` was refused in 0.008 s before any build. Its three small items are fixed in the next commit: the curl example now says to run it from the repository root, `make compare` is described by what it compares (golden, boundary and verified-cost households plus 10,000 seeded) rather than a count, and the README says the npm advisories for `reference/` are in test-only dependencies.

## Local Qodo review

| Loop | Findings | Outcome |
|---|---|---|
| 1 (`38f9d42` changes) | action_required: post-change transcript never committed | Planned: it is `clean-checkout-2.md`, made after the change was pushed. |
| 1 | remediation: the guide misstates which tests need QC | Partly valid: today all 4 skips need the QC file, but a clone without tags skips more. The README now says both. |
| 1 | informational: a shell `PORT` overrides the serve default | Left for the maintainer (informational). |
| 1 | informational: the npx location test can be fooled | Left for the maintainer (informational). |
| 2 (after the run-2 fixes) | remediation: the committed transcript predates the final serve and README code | Valid: run 2 covers `38f9d42`. A third clean-checkout run on the final commit is `clean-checkout-3.md`. |
| 2 | informational: the example test accepts any non-empty rule citation | Left for the maintainer (informational). |
| 2 | the four loop-1 findings carried over | Answered in loop 1 above. |

The commit `1853320` (README wording and the third transcript) had no separate local review; the PR review below covered it.

## Qodo PR review of `1853320`

| Finding | Outcome |
|---|---|
| The example request misses custom ports | **Fixed.** The curl uses `"http://127.0.0.1:${PORT:-8000}/api/calc"`, the same port `make serve` uses; a test checks it. |
| Invalid ports can still trigger a UI build | **Fixed.** Under `make -j` the port check and the UI build ran in parallel. `serve` now depends only on `port-check` and runs `$(MAKE) web` from its recipe, so nothing is built until the port passes. Test: `make -j4 serve PORT=abc` fails with the port message and no build (red on the old Makefile). |
| informational: the npx location test can be fooled | Left for the maintainer (informational). |

Local review of that round: the second terminal has no `PORT`, so the README now says to `export PORT=<that port>` there first when the server was started with one.
