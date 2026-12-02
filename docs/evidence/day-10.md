# Day 10: Diagram

Status: **NEEDS OWNER STEP** (approve and merge the diagram PR). Post the text between the two horizontal rules.

---

**Recount, day 10: the factory diagram, tested against the real gates**

[`docs/factory.mmd`](https://github.com/Prashant-thakur77/recount/blob/744671d41655ecd8afd344650db9fe350a5ce234/docs/factory.mmd) ([PR #43](https://github.com/Prashant-thakur77/recount/pull/43)) draws the path: ticket → runner → Codebase Wisdom → failing test → implement, with skills → local Qodo review → quality gate (→ `needs-human` after two loops) → PR → Qodo PR review → Review Resolver → CI jobs → approval guard and a human → merge → deploy to AWS Lambda → live smoke test. Appeal fixes also go from merge to the lookback.

Each box has a `%% ref` comment naming the file or CI job that implements it, or "planned" with its ticket. Fourteen tests in `tests/docs/test_factory_diagram.py` check that every ref exists, every `ci.yml` job is in the diagram, every planned box says planned in its label, and a planned job that starts to exist must drop the mark. Seven deliberate mutations of the diagram each fail at least one test, and Mermaid 11.4.1 parses it ([`evidence/runs/T-037/`](https://github.com/Prashant-thakur77/recount/tree/744671d41655ecd8afd344650db9fe350a5ce234/evidence/runs/T-037)).

Walked through with a real ticket, T-012 ([issue #23](https://github.com/Prashant-thakur77/recount/issues/23)): the failing test went in first as its own commit and CI's `unit` job went red; the fix followed; Qodo's PR review ran twice; `engine-vs-reference` stayed red on [PR #24](https://github.com/Prashant-thakur77/recount/pull/24) until the reference fix in [PR #26](https://github.com/Prashant-thakur77/recount/pull/26). The merge box hasn't happened yet. Nothing is on `main`, because merging is mine to do.

Lesson: on the branch where the diagram was drawn, `benefit-delta`, `repro-first` and the lookback didn't exist, so they're marked planned. They now exist in PRs #36, #42 and #38 on other stacks. When the stacks meet, the test will fail until those marks come off. The diagram can't quietly claim a gate that isn't there, and it can't keep calling a real one planned.

Evidence:
- Diagram: https://github.com/Prashant-thakur77/recount/blob/744671d41655ecd8afd344650db9fe350a5ce234/docs/factory.mmd
- PR: https://github.com/Prashant-thakur77/recount/pull/43
- Gate record and Mermaid parse: https://github.com/Prashant-thakur77/recount/blob/744671d41655ecd8afd344650db9fe350a5ce234/evidence/runs/T-037/review.md, https://github.com/Prashant-thakur77/recount/blob/744671d41655ecd8afd344650db9fe350a5ce234/evidence/runs/T-037/mermaid-parse.txt

---

## Before posting, you need to:

1. Approve and merge PR #43, after the PRs it is stacked on (#3 → … → #35 → #41 → #43, in order). The runbook's Day 10 step is your approval of the merge.
2. Before merging, comment `/review` on PR #43: Qodo's latest review is of `4f3705f`, and the head is `744671d`.
3. When the stacks are merged together, drop the "planned" marks for `benefit-delta`, `repro-first` and the lookback (the diagram test will require it).
4. After the merge, you can change the diagram links from the commit SHA to `main`.
