# Day 9: Quality gate

Status: **READY**. Post the text between the two horizontal rules.

---

**Recount, day 9: the quality gate, and what it does with Low findings**

The gate is in [AGENTS.md](https://github.com/Prashant-thakur77/recount/blob/60f65bb9ff10290cd7c5ff57bf3d712d8950f6fb/AGENTS.md). It runs on every change before commit and again on the PR. Review the changes with the ticket's criteria and decisions as context. Fix every valid High or Medium finding, in all categories. Leave Low findings unchanged and list them for the maintainer. Rerun until it's met. On the PR, run Review Resolver and confirm the latest review covers the head commit. If anything at or above the threshold remains, or two loops pass without progress, report NOT DONE and add `needs-human`.

Applied to the engine ([`evidence/runs/T-004/review.md`](https://github.com/Prashant-thakur77/recount/blob/60f65bb9ff10290cd7c5ff57bf3d712d8950f6fb/evidence/runs/T-004/review.md)): 3 local loops, 4 findings fixed, none dismissed. One informational finding, "Failed wheel builds in tests hide uv's error output", was left unchanged and listed. [PR #8](https://github.com/Prashant-thakur77/recount/pull/8) lists it again under "Low or informational findings left for the maintainer", and Qodo's review of the PR still shows it open, which is the intended state.

The two-loop stop fired on T-025. A stored finding kept describing workflow code that had already been rewritten, and local loops 6 and 7 made no progress on it. The loop stopped there, and the finding is listed for the maintainer with the reason instead of being dismissed ([`evidence/runs/T-025/review.md`](https://github.com/Prashant-thakur77/recount/blob/edfed969edc86d868d2cbb0cb8cc760cb04cf462/evidence/runs/T-025/review.md)). T-026 hit the same case with two stale findings ([`evidence/runs/T-026/review.md`](https://github.com/Prashant-thakur77/recount/blob/28125641f2cf7da1a314e1b33723233a5cfb3bba/evidence/runs/T-026/review.md)).

Lesson: without the stop rule, a stale finding turns into an endless loop or a quiet dismissal. With it, it becomes a short note a person can check in a minute.

Evidence:
- The gate: https://github.com/Prashant-thakur77/recount/blob/60f65bb9ff10290cd7c5ff57bf3d712d8950f6fb/AGENTS.md (section "Quality gate")
- Low finding flagged: https://github.com/Prashant-thakur77/recount/blob/60f65bb9ff10290cd7c5ff57bf3d712d8950f6fb/evidence/runs/T-004/review.md and https://github.com/Prashant-thakur77/recount/pull/8
- Two-loop stop: https://github.com/Prashant-thakur77/recount/blob/edfed969edc86d868d2cbb0cb8cc760cb04cf462/evidence/runs/T-025/review.md

---

## Before posting, you need to:

1. Post it in the Day 9 Discussion. No other owner step.
