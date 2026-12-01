# T-005 local Qodo review (quality gate)

Ticket: https://github.com/Prashant-thakur77/recount/issues/9
Command: `qodo review --base origin/t/7-engine-v0 --ticket <issue #9> --context-file <decisions> --extended`. Stacked on T-004 (PR #8).

| Loop | Result |
|---|---|
| 1 | 3 new |
| 2 | 1 new (informational), 3 resolved |

| Finding | Level | Outcome |
|---|---|---|
| Some household sizes evade comparison | remediation recommended | Fixed: the corpus draws every size 1 to 22; a test asserts it |
| Some unknown statuses evade comparison | remediation recommended | Fixed: initial months, State TANF rounding and the child support exclusion are generated; a test asserts each path appears |
| Two CI jobs lack the required Node setup | remediation recommended | Fixed: every job that runs `make setup` sets up Node 20 |
| Committed comparison evidence can drift from the generator | informational | Left unchanged: `compare.json` is the dated record of this run; CI reruns the comparison on every pull request. Listed for the maintainer. |

Gate: met. No finding dismissed.

## Result

`make compare` (seed 20270: 10,000 generated households, 120 boundary households and 18 golden): **10,138 of 10,138 agree** on status, allotment and net income. Corpus SHA-256 `3892d11b4134d794f064647cab44f6371da77f7b581065855749c789da242669`. Full report with status counts: `compare.json`.

Local checks: Python 305 tests (including the comparison's own tests), TypeScript 25 tests, `tsc --noEmit` clean, `make verify` 4/4. No file under `engine/` changed.

## PR review (Qodo on GitHub, PR #10) and Review Resolver

Review of `3964b03`: 4 findings, all fixed.

| Finding | Fix |
|---|---|
| Five golden households skip the net income check | Hand-worked net incomes added for G08, G09, G13 and G16; the reference test asserts net income for every case (a case with none must yield none). |
| Threshold regressions can escape CI | 120 boundary households (at, and one dollar over, each gross and net limit, sizes 1 to 10, three income areas); a test asserts at = eligible and over = ineligible |
| Reference calculation depends on disk reads and a module cache | `calculateWith(data, household, options)` is pure over data loaded once; `calculate` is a thin convenience wrapper |
| Large valid incomes produce the wrong net | Inputs convert to BigInt exactly; the CLI keeps integers beyond 2^53 exact in and out (test reproduces the reviewer's case: 200 cents in both engines) |

Local review of these fixes: 0 new; only the informational item listed.
