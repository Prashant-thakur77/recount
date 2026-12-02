# Day 17: Agent decision

Status: **INCOMPLETE**. Missing: the Agent Session Review of the shelter fix (PR #24) against the appeal text, the verdict, and the "Copy as Markdown" export. These need the skill installed and a review done in the browser. The PR and the appeal it should be checked against both exist. The text below is a skeleton.

---

**Recount, day 17: checking the shelter fix against the appeal it answers**

The appeal: [`data/appeals/A-001.md`](https://github.com/Prashant-thakur77/recount/blob/60f65bb9ff10290cd7c5ff57bf3d712d8950f6fb/data/appeals/A-001.md) (constructed). Its order: recompute with an excess shelter deduction of $1,193, which gives $217 a month, and restore the under-issued months under 7 CFR 273.17.

The fix: [PR #24](https://github.com/Prashant-thakur77/recount/pull/24), which rounds the excess shelter deduction once.

Agent Session Review of PR #24:
- Requirements and decisions against the appeal text: [what matched, what didn't].
- Code map: [which files and functions it pointed to].
- One consequence I checked with a test: [for example, `test_the_qc_unit_gets_usdas_benefit` gives the $1,193 deduction and the $217 benefit; or the property test that no allotment goes down].
- My verdict: [accept, or what's missing].

[Pasted "Copy as Markdown" output, or a link to it.]

Lesson: [one sentence].

Evidence:
- PR: https://github.com/Prashant-thakur77/recount/pull/24
- Appeal: https://github.com/Prashant-thakur77/recount/blob/60f65bb9ff10290cd7c5ff57bf3d712d8950f6fb/data/appeals/A-001.md
- Red and green record: https://github.com/Prashant-thakur77/recount/blob/60f65bb9ff10290cd7c5ff57bf3d712d8950f6fb/evidence/runs/T-012/red-green.md
- Review export: [link]

---

## Before posting, you need to:

1. Install the skill: `qodo skills install qodo-agent-session-review` (needs Python 3.9+ and Qodo CLI 2.3.1+).
2. In an agent session, ask: "Open pull request https://github.com/Prashant-thakur77/recount/pull/24 in Agent Session Review." Review it in the browser.
3. Compare its Requirements and Decisions with the appeal's findings and order, read the Code map, and check one consequence by running the named test.
4. Write your verdict, use "Copy as Markdown", and fill the skeleton.
