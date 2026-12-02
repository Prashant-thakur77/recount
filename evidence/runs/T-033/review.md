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

Before loop 3 the base branch `t/48-reliability` moved (lookback state-machine commits), so the branch was rebased onto it.

| Loop | Result |
|---|---|
| 3 | 5 new, 1 still open, 0 resolved |

| Finding (loop 3) | Outcome |
|---|---|
| Forged approvals can close appeals (action required, `lookback/state_machine.py`) | Not this branch's change: the review compared against a base that had moved on, so the base's new GitHub checks showed up as removed. Resolved by rebasing onto the current `origin/t/48-reliability`; this branch does not touch `lookback/` |
| Household details reach the model provider (still open) | Already fixed in loop 2 (the tool result no longer carries the household); the review re-reported it at the old line. Recorded as the known re-attribution stall |
| Lowering advice can pass unflagged (recommended) | The check now also catches "to lower your benefit", "lower your allotment" and a sentence-initial imperative ("Lower the allotment ..."), while "applied to lower net income" and "lower net income means a higher benefit" still pass. Tests both ways |
| Spelled-out dollar amounts go unchecked (recommended) | A minus sign is now kept ("-$673.00" no longer matches $673.00; "-$706.00" matches the shelter line as the tool shows it). Other currency symbols and spelled-out sums decline. Tests added |
| Unfounded case decisions can be shown (recommended) | Decision words (approved, denied, denial, entitled, award, terminated, sanction) now decline, and the prompt tells the model not to use them. Tests added |
| Rejected questions can tax the server (recommended) | The process ceiling is checked before a caller is recorded, so a rejected caller is never added, and the stale-caller sweep runs at most once a minute. Test added |

| Loop | Result |
|---|---|
| 4 | 2 new, 1 still open, 5 resolved |

| Finding (loop 4) | Outcome |
|---|---|
| Answers can cite the wrong benefit line (recommended) | The allotment is now an amount of the last benefit line only (the minimum top-up, the floor or 30% of net income), not of the maximum allotment. Test: "$673.00" cited to `SNAP.MAX_ALLOTMENT` declines |
| Corrected inputs retain a false warning (informational) | Editing the household or the question clears the warning. Playwright test added |
| Household details reach the model provider (still open) | Same stale re-attribution as loop 3: `tool_payload()` has not copied the household since loop 2 (`grep model_dump api/ask.py` finds nothing). Left for the PR review to confirm |

| Loop | Result |
|---|---|
| 5 | 0 new, 1 still open, 2 resolved |

Loop 5 found nothing new. The one finding still open, "Household details reach the model provider", describes code removed in loop 2 (`tool_payload()` no longer copies `Household.model_dump()`, and `test_the_tool_result_is_the_engine_output_in_dollars` checks that no `household` block or `categorically_eligible` field reaches the model). The local review keeps it attributed to the old line; the PR review is the arbiter.

Local after loop 5: ruff, ruff format, mypy (strict), pytest and verify 8/8 clean; 25 Playwright tests pass; `docker build .` succeeds and the container answers `/api/health` ok and `POST /api/ask` 503 not_configured.

## PR review round at `a223d45`

| Finding | Severity | Outcome |
|---|---|---|
| Amounts written without a $ sign skip the check | remediation_recommended | Fixed. The check is now fail-closed: every figure in an answer is read as a dollar amount, with or without "$" ("212 dollars", "USD 212", "US$212", "212.00", "760.00/month", a bare "212"), and must be an amount of a line cited in the same paragraph. Only non-money figures are masked first: line and excerpt ids, percentages, regulation references, fiscal years and dates, household sizes, ages and ordinals. A figure with a scale ("$706k"), in cents or with more than two decimals declines; spelled-out sums (now every number word, and "... a month"), any currency sign but "$", "A$"/"C$"-style dollars, a currency code other than USD beside a figure and other countries' dollars decline. The prompt also asks for no other figures. Tests: 18 new cases in `test_an_unverifiable_answer_is_declined` and `test_amounts_without_a_dollar_sign_are_checked_and_pass_when_cited` |
| Spend and per-caller limits do not hold on Lambda | remediation_recommended | Fixed without new AWS resources and without any AWS change from here. `infra/ask-limits.sh` (for the maintainer) reserves N concurrent executions on the function and sets `RECOUNT_MAX_INSTANCES=N`, keeping the existing environment variables. Each process takes its share (`30 // N` a minute, `max(1, 5 // N)` per caller). On Lambda without a valid `RECOUNT_MAX_INSTANCES` the route answers 503 and never calls the model. `api/routes/ask.py` states exactly what holds (at most 30 conversations a minute, and 5 per caller with N=5, while the same environments serve) and what does not (a replaced environment starts with empty counters; the hard spend ceiling is the workspace spend limit). Tests: fail-closed on Lambda, invalid caps, per-environment shares, shares never exceeding the ceiling, script and route agree on the variable |

Local review on this round: loop 1 found one new issue on the change, "Foreign-currency amounts pass verification" (`A$673.00` read as $673.00), fixed as above with tests (`A$`, `C$`, `NZD`, `SGD` and "Canadian dollars" now decline). Loop 2: 0 new; that finding stays listed with a quote of the old line (the known re-attribution stall), as does the stale "Household details reach the model provider" from loops 3 to 5. The PR review is the arbiter.

Ask Recount stays disabled live: there is no `ANTHROPIC_API_KEY`, and on Lambda it now also needs `infra/ask-limits.sh` to have run.

## PR review round at `b7338f6`

| Finding | Severity | Outcome |
|---|---|---|
| False dollar claims pass answer checks: the "size of N" exemption masked N even in "size of 760 dollars" | action_required | Fixed. One guard (`_MONEY_AFTER`) now wraps every exemption: none masks a figure followed by more digits, a letter ("760k"), a "$" (with or without a space), a currency word (dollars, USD, buck, bucks, cents) or a scale word. The per-pattern guards it replaces are gone, and "buck" also counts as a currency word for amounts. Tests: 11 new cases in `test_an_unverifiable_answer_is_declined` ("size of 760 dollars", "household of 760 USD", "aged 760 dollars", "in 2026 dollars", "Section 760.00 dollars", "760th dollar", "aged 760$", "aged 760 $", "Section 760k dollars", "size of 760 thousand", "aged 760 buck"); the first five failed before the fix |

Local review: loop 1 raised "Amounts with a trailing $ or scale can skip the check" on the first version of the guard, which was valid and is fixed above (the last five test cases). Loop 2: 0 new; that finding stays listed with a quote of the removed lookahead (the known re-attribution stall), as does the stale "Household details reach the model provider". Gate: ruff, ruff format, mypy, `make test` (720 passed, 4 skipped) and `make verify` 8/8 clean.
