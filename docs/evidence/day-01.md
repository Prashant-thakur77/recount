# Day 1: First delivery

Status: **READY**. Post the text between the two horizontal rules.

---

**Recount, day 1: a SNAP allotment engine where every line cites the regulation**

Recount is for SNAP advocates and caseworkers. When a household wins a fair hearing because its benefit was computed wrong, Recount turns the decision into a failing test, ships a reviewed fix through a human-guarded gate, then replays past determinations to find other households the same bug under-paid. It never lowers a benefit on its own. A person does that.

The first delivery is the engine ([ticket #7](https://github.com/Prashant-thakur77/recount/issues/7), [PR #8](https://github.com/Prashant-thakur77/recount/pull/8)). It computes the FY2027 allotment for one household in integer cents. Each line of the explanation carries a 7 CFR 273 paragraph id and its verbatim text from the regulation registry. When the federal formula can't settle a case (a state option, an unknown asset value), the engine returns INCONCLUSIVE with a reason instead of guessing.

From the gate record ([`evidence/runs/T-004/review.md`](https://github.com/Prashant-thakur77/recount/blob/60f65bb9ff10290cd7c5ff57bf3d712d8950f6fb/evidence/runs/T-004/review.md)): the local Qodo review took 3 loops and 4 findings were fixed, including a wheel that shipped without its parameters and a false asset denial. After the PR review fixes, 300 tests pass, with 18 golden households among them. The deployed demo household returns exactly $673.00 ([`evidence/runs/T-009/smoke-live.txt`](https://github.com/Prashant-thakur77/recount/blob/60f65bb9ff10290cd7c5ff57bf3d712d8950f6fb/evidence/runs/T-009/smoke-live.txt)).

Lesson: Qodo's PR review flagged "Households that cannot qualify come back undecided". I checked INCONCLUSIVE before INELIGIBLE, so an unknown asset value hid a household that had already failed the income test. I had treated "unknown means inconclusive" as the safe default. It isn't safe when it masks a definite answer. A definite ineligible finding now decides the status, the unknowns stay listed, and a test covers it.

Evidence:
- PR: https://github.com/Prashant-thakur77/recount/pull/8
- Qodo review: https://github.com/Prashant-thakur77/recount/pull/8#issuecomment-7323615866
- CI (all green): https://github.com/Prashant-thakur77/recount/actions/runs/46732712175
- Gate record: https://github.com/Prashant-thakur77/recount/blob/60f65bb9ff10290cd7c5ff57bf3d712d8950f6fb/evidence/runs/T-004/review.md
- Investigation before coding: https://github.com/Prashant-thakur77/recount/blob/60f65bb9ff10290cd7c5ff57bf3d712d8950f6fb/evidence/runs/T-004/wisdom.md

---

## Before posting, you need to:

1. Post it in the Day 1 Discussion. Qodo is already connected (its review comments are on every PR), so no setup step is left.
