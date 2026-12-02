# T-008 local Qodo review (quality gate)

Ticket: https://github.com/Prashant-thakur77/recount/issues/13

| Loop | Result |
|---|---|
| 1 | 5 new |
| 2 | 1 new (informational), 5 resolved |

| Finding | Level | Outcome |
|---|---|---|
| A rounding note shows the wrong percentage | remediation recommended | Fixed: only notes written in cents are reformatted, and never a number followed by `%` (e2e test) |
| Failed calculations leave an old amount | remediation recommended | Fixed: invalid input or a failed request clears the result (e2e test) |
| Demo households can show another's result | remediation recommended | Fixed: each run takes a ticket; only the newest may set result, error or busy state |
| Ineligible results conceal unknown facts | remediation recommended | Fixed: ineligible and inconclusive reasons are shown together (e2e test) |
| A clean start serves no calculator | remediation recommended | Fixed: `make serve` builds the UI first |
| Calculate button can stay stuck on Calculating | informational | Fixed anyway (one line): the invalid-input path clears the busy state |

Gate: met. No finding dismissed.

Local checks: `tsc --noEmit` clean, `vite build` ok, Playwright 6 of 6 pass against the real API serving the built UI. Screenshot of the CBPP household: `calculator-cbpp.png`.

## PR review (Qodo)

| Finding | Outcome |
|---|---|
| Misplaced commas change SNAP allotments (`web/src/money.ts`) | Fixed. `parseDollars` accepts commas only as thousands separators (`1,250`, `$1,200.00`); `1,50` is now a validation error instead of $150.00. Browser tests: `a misplaced thousands separator is an error, never another amount`, `grouped thousands and a dollar sign are read as typed`. |
| Edited households show an old allotment (`web/src/Calculator.tsx`) | Fixed. Every edit retires the run in flight (its ticket is no longer the newest), clears the result and message on screen and re-enables Calculate. Browser tests: `editing a household clears the result worked out for the old inputs`, `a calculation still in flight never appears beside edited inputs` (the calculation is held until after the edit). |
| Special households get ordinary results (`web/src/Calculator.tsx`) | Fixed. The form now carries the fixture's fiscal year, program, utility treatment, initial-month flag and the income-rounding option into the request, and shows controls for each. Browser test: `a demo household's special facts and State options are sent, not replaced by defaults` (checks the request body and the inconclusive result). |

Failing tests were committed first, then the fix. `make e2e`: 11 passed. `make lint`, `make test`, `make verify` clean.

## PR review round 2 (Qodo)

| Finding | Outcome |
|---|---|
| Demo load failures vanish after an edit (`web/src/Calculator.tsx`) | Fixed. A failure to load the demo households now has its own state, shown under the picker with a "Load demo households again" button; edits clear only the calculation's message. Failing browser test first: `a failed demo load stays on screen after an edit and can be retried` (the fixtures request fails, an edit leaves the message, the retry loads the households and the CBPP household calculates). `make e2e`: 12 passed. |

## Qodo PR review of 621ff53 (1 finding)

| Finding | Level | Outcome |
|---|---|---|
| Retry button drops keyboard focus: `loadFixtures` cleared the error before the request, unmounting the "Load demo households again" button the user had just pressed | remediation recommended | Fixed. The error and its button stay until the request settles; on success focus moves to the demo-household list, on failure it stays on the button. Test first (red commit `163c382`): e2e "retrying the demo load from the keyboard keeps focus on the page", which presses Enter on the button rather than clicking. All 13 e2e tests, `make lint`, `pytest` (340) and the reference tests (29) pass; local Qodo gate: no findings. |
