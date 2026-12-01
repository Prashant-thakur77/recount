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
