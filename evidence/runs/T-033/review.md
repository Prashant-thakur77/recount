# T-033 local Qodo review (quality gate)

Ticket: https://github.com/Prashant-thakur77/recount/issues/52

Command: `qodo review --base origin/t/48-reliability --ticket <issue> --context-file <decisions> --extended -- . ':(exclude)web/package-lock.json' ':(exclude)uv.lock'`

| Loop | Result |
|---|---|
| 1 | 7 new (1 action required, 6 recommended) |

| Finding (loop 1) | Fix |
|---|---|
| Model-typed numbers drive the calculator when no household is attached (recommended) | The tool now takes no input and always runs the household attached to the request. With no household, `/api/ask` declines (`no_household`) without calling the model. A test sends a forged household in the tool input and checks the calculator still ran the attached one |
| Eligibility and benefit-lowering guard misses common wording (recommended) | Any eligibility word (eligib*, ineligib*, qualif*) now declines, and the prompt tells the model not to use them. The lowering check now catches modal and advice verbs (could, can, may, should, consider, report ...) in either order. Tests cover "likely eligible", "this case is eligible", "could reduce the allotment" and "could be lowered"; a plain description of the formula still passes |
| Dollar amounts without a dollar sign escape the answer check (recommended) | "706 dollars" / "706 USD" forms are checked too, and an amount with more than two decimals is rejected instead of truncated. Tests added |
| Live questions can time out mid-answer (action required) | A 25-second deadline inside the 30-second Lambda timeout; each model call gets the time left as its timeout, SDK retries are off and effort is `low`. Out of time declines. Test added |
| Answers can misattribute an amount (recommended) | Each amount in a paragraph must now be an amount of a line cited in that same paragraph (its amount, an amount in its note, or the allotment for a benefit line). Test: $706.00 cited to the 30%-of-net-income line declines |
| One caller can block everyone's questions (recommended) | Per-caller limit (5 a minute, keyed on the last X-Forwarded-For entry, which AWS appends) plus a process ceiling (30 a minute). Tests: a second caller still gets through, a spoofed first entry does not make a new caller |
| Edited questions can show an old answer (recommended) | Editing the question retires the answer and any request in flight. Playwright test added |

| Loop | Result |
|---|---|
| 2 | 1 new, 0 still open, 7 resolved |

| Finding (loop 2) | Fix |
|---|---|
| Household details reach the model provider (recommended) | The tool result now carries only the calculation (status, allotment, lines with their notes). The household's raw inputs are no longer copied into it. Test checks no `household` block and no `categorically_eligible` field reach the model |
