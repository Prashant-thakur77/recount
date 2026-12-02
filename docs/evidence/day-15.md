# Day 15: Show your factory

Status: **NEEDS OWNER STEP** (post publicly, then link the post here and in the Discussion). Both drafts below use only numbers from the files named under "Where each number comes from".

---

## Public post, LinkedIn length

A won appeal (constructed for the demo) became a failing test, a guarded fix, and 4,203 more households found.

I'm building Recount for the Qodo hackathon, "Build a Software Factory in 30 Days" [tag Qodo]. It's a tool for SNAP advocates and caseworkers. When a family wins a fair hearing because its benefit was computed wrong, Recount turns that decision into a failing test, fixes the rule through a reviewed PR that a person merges, and replays past determinations to find everyone else the same bug under-paid.

The first real bug came from checking the engine against USDA's own benefit calculations on 44,275 FY2024 quality-control cases. The engine rounded half of income before subtracting it from shelter costs; USDA rounds once. 2,288 cases came out up to a dollar a month short. The failing test went in first and CI went red. After the fix, exact match rose from 91.72% to 96.37%.

Then the replay, on a constructed appeal and a simulated FY2024 issuance history: 531,379 monthly determinations rechecked, 4,203 other households under-paid across 30,526 household-months, $30,526 to restore. 0 benefits reduced, 0 adverse actions. The 72 cases the engine couldn't settle are listed for a person to check.

A dollar a month is small. It's also food money, and almost nobody appeals over a dollar.

Code, evals and the source file for every number: https://github.com/Prashant-thakur77/recount

## Public post, X length (276 characters with a 23-character link)

A constructed SNAP appeal became a failing test, a guarded fix and a replay. Recount matches USDA's benefit math on 96.37% of 44,275 FY2024 cases (was 91.72%). Simulated replay: 4,203 more households under-paid, $30,526 owed, 0 benefits cut. [tag Qodo] github.com/Prashant-thakur77/recount

---

## Discussion post (after the public post is up)

**Recount, day 15: the factory, shown in public**

Public post: [link to the LinkedIn or X post]

It tells one path through the factory: E1 found a rounding bug on 2,288 of 44,275 USDA quality-control cases; the reproducing test went red first ([run 46743079914](https://github.com/Prashant-thakur77/recount/actions/runs/46743079914/job/142985231710)); the fix in [PR #24](https://github.com/Prashant-thakur77/recount/pull/24) raised exact match from 91.72% to 96.37%; and the lookback for the constructed appeal A-001 found 4,203 other households under-paid, $30,526 to restore and 0 adverse actions, on a simulated issuance history.

Lesson: the honest framing took more words than the exciting one. "Constructed" and "simulated" had to stay in, because the appeal is constructed and the issuance history is generated from a published seed. The numbers are real outputs of real runs on those inputs, and every one traces to a committed file.

### Where each number comes from

- 44,275 compared, 91.72% before, 96.37% after, 2,288 shelter cases: [`evals/NEGATIVE_RESULTS.md`](https://github.com/Prashant-thakur77/recount/blob/60f65bb9ff10290cd7c5ff57bf3d712d8950f6fb/evals/NEGATIVE_RESULTS.md), [`evals/results/e1.json`](https://github.com/Prashant-thakur77/recount/blob/60f65bb9ff10290cd7c5ff57bf3d712d8950f6fb/evals/results/e1.json), [`evidence/runs/T-012/red-green.md`](https://github.com/Prashant-thakur77/recount/blob/60f65bb9ff10290cd7c5ff57bf3d712d8950f6fb/evidence/runs/T-012/red-green.md)
- 531,379 determinations, 4,203 other households, 30,526 rows, $30,526 (3,052,600 cents), 72 inconclusive, 0 adverse actions: [`evidence/runs/A-001/lookback.json`](https://github.com/Prashant-thakur77/recount/blob/60f65bb9ff10290cd7c5ff57bf3d712d8950f6fb/evidence/runs/A-001/lookback.json) (`timeline: "simulated: FY2024 issuance, lookback as of 2024-10-15"`)
- "up to a dollar a month": double rounding takes up to $1 from the shelter deduction ([issue #23](https://github.com/Prashant-thakur77/recount/issues/23)); 30,526 remedy rows total 3,052,600 cents, $1 each
- The constructed appeal: [`data/appeals/A-001.md`](https://github.com/Prashant-thakur77/recount/blob/60f65bb9ff10290cd7c5ff57bf3d712d8950f6fb/data/appeals/A-001.md)

---

## Before posting, you need to:

1. Replace `[tag Qodo]` with Qodo's handle on the network you post to, and post one of the two versions publicly from your own account.
2. Keep "constructed" and "simulated" in whichever version you post. The appeal is constructed and the issuance history is generated; the README, final post and video must use these same numbers.
3. Paste the public post's link into the Discussion post above and post it in the Day 15 Discussion.
