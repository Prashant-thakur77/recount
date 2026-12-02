# Day 19: Analytics

Status: **INCOMPLETE**. Missing: the Qodo Analytics view (filters, date range, counts), the 2 or 3 findings opened from it, and the factory change or reasoned no-change that follows. Analytics needs portal access. The text below is a skeleton.

---

**Recount, day 19: are engine findings mostly requirement gaps or correctness bugs?**

Question: across the PRs that change `engine/`, `reference/` and `engine/params/`, are Qodo's findings mostly requirement gaps or correctness bugs?

Filters: repository `Prashant-thakur77/recount`, date range [from] to [to], [other filters].

Counts: [by category, copied from the Analytics view].

Findings opened from the view:
1. [finding, PR, what it was]
2. [finding, PR, what it was]
3. [optional]

What the factory changes because of it: [the change, for example adding a citation check to the `golden-household-check` skill, with a PR link], or [why no change is needed].

Lesson: [one sentence].

Evidence:
- Analytics screenshot: [link]
- Findings: [links]
- Factory change: [PR link]

---

## Before posting, you need to:

1. Open Qodo Analytics for this repository (if your account can't, keep this day INCOMPLETE and post the blocker with a screenshot).
2. Ask the one question above, with a stated date range, and copy the counts.
3. Open 2 or 3 of the findings and decide on one factory change, or write down why none is needed.
4. A starting point, not for the post: the per-PR categories from `qodo read pr-review-session findings` on 2 Dec 2026 were PR #8 (engine): Correctness 2, Observability 2, Reliability 2; PR #24 (engine fix): Correctness 2; PR #10 (reference): Correctness 2, Reliability 1, Maintainability 1; PR #20 (reference fix): Correctness 1; PR #26 (reference fix): none; PR #6 (FY2027 parameters): Correctness 3, Reliability 1; PR #18 (FY2024 parameters): Correctness 4, Reliability 1. That output has no "requirement gap" category, so the Analytics view is what answers the question.
