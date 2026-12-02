# Day 12: Full picture

Status: **READY**. Post the text between the two horizontal rules.

---

**Recount, day 12: Qodo checked an appeal criterion against the code**

[Ticket #37](https://github.com/Prashant-thakur77/recount/issues/37) (T-020) is the appeal lifecycle as an audited state machine. Criterion 3 reads: "`merged` and `closed` can only be reached by a person, never by an agent." The code is in [PR #38](https://github.com/Prashant-thakur77/recount/pull/38), which references the ticket.

Qodo's review cited issue #37 directly and raised an action-required finding, "Agents can merge or close appeals". `Appeal.move` trusted a caller-supplied `human` boolean, so an agent passing `human=True` could close an appeal, and the test only covered `human=False`.

The fix ([`evidence/runs/T-023/review.md`](https://github.com/Prashant-thakur77/recount/blob/60f65bb9ff10290cd7c5ff57bf3d712d8950f6fb/evidence/runs/T-023/review.md)): the flag is gone. A move to `merged` or `closed` needs an actor on the appeal's list of people, and agent or bot names can never be on that list. The move has to name the PR and who merged or approved it, that person has to be the actor, and every refusal is written to the hash-chained ledger. Qodo re-attributed the finding as implemented.

Qodo then raised a follow-up against the same criterion, which is still open: "An agent can record a human merge under a listed name". Nothing authenticates the caller, so code that can call `move()` can pass a person's name. That's true. The real guard on a merge is branch protection and a person merging on GitHub, and the state machine records what happened. I've left the finding open and listed rather than pretend a Python check can prove who is at the keyboard.

Lesson: "never an agent" is a requirement about identity, and a flag in a function signature can't meet it. Qodo caught it because it read the criterion from the issue, not only the diff.

Evidence:
- Ticket: https://github.com/Prashant-thakur77/recount/issues/37
- PR: https://github.com/Prashant-thakur77/recount/pull/38
- Qodo review: https://github.com/Prashant-thakur77/recount/pull/38#issuecomment-7326386109
- Fix record: https://github.com/Prashant-thakur77/recount/blob/60f65bb9ff10290cd7c5ff57bf3d712d8950f6fb/evidence/runs/T-023/review.md (section "PR review (Qodo, PR #38)")

---

## Before posting, you need to:

1. Comment `/review` on PR #38: Qodo's latest review is of `2aa0d2c`, and the head is `1db94d4`. Check that the "Agents can merge or close appeals" finding is still shown as implemented on the head.
2. Decide on the open finding "An agent can record a human merge under a listed name". The post says it is open; if you resolve or dismiss it before posting, change that paragraph.
