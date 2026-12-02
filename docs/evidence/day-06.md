# Day 6: Codebase Wisdom

Status: **READY**. Post the text between the two horizontal rules. (See the note under "Before posting" about which ticket it covers.)

---

**Recount, day 6: Codebase Wisdom before the engine was written**

Before writing the engine (T-004), I ran Qodo's Codebase Wisdom read tools on the ticket and saved the result in [`evidence/runs/T-004/wisdom.md`](https://github.com/Prashant-thakur77/recount/blob/60f65bb9ff10290cd7c5ff57bf3d712d8950f6fb/evidence/runs/T-004/wisdom.md).

With nothing merged yet, some tools had little to say, and the record says so: `pull-request stats` returned `MT-NOT-FOUND` and `cross-repo relations` found nothing. The useful output came from `codebase list-prs`, which showed three open stacked PRs (so the engine had to sit on top of #6), and `codebase grep` on the parameter branch, which confirmed how `engine/params/fy2027.json` keys its tables.

That shaped the plan. Reuse the regulation registry (49 entries at the time) for every explanation line. Read parameters by fiscal year, with no amounts in engine code. Map the three Alaska allotment areas to the one Alaska income area. Return INCONCLUSIVE where the regulation leaves the choice to states, such as TANF income rounding or the child support option. It also carried forward three things earlier reviews had flagged: the minimum benefit comes from the table, not 8% of the maximum; no floats in money; no silent fallbacks.

The same step changed later designs too. For the runner it showed that stacked PRs have no closing-issue references, and for the factory diagram it showed that `benefit-delta` and `repro-first` didn't exist on that branch yet, so the diagram marks them planned ([`T-035/wisdom.md`](https://github.com/Prashant-thakur77/recount/blob/85d6cdbcea915d7bc95fee4d78c1b3fc7d9b0749/evidence/runs/T-035/wisdom.md), [`T-037/wisdom.md`](https://github.com/Prashant-thakur77/recount/blob/744671d41655ecd8afd344650db9fe350a5ce234/evidence/runs/T-037/wisdom.md)).

Lesson: on a young repo the history tools come back empty. The investigation still paid off, because it read the open stack and the earlier review findings, and those turned into engine requirements before any code existed.

Evidence:
- Investigation: https://github.com/Prashant-thakur77/recount/blob/60f65bb9ff10290cd7c5ff57bf3d712d8950f6fb/evidence/runs/T-004/wisdom.md
- Ticket: https://github.com/Prashant-thakur77/recount/issues/7, PR: https://github.com/Prashant-thakur77/recount/pull/8
- Later investigations: https://github.com/Prashant-thakur77/recount/blob/85d6cdbcea915d7bc95fee4d78c1b3fc7d9b0749/evidence/runs/T-035/wisdom.md and https://github.com/Prashant-thakur77/recount/blob/744671d41655ecd8afd344650db9fe350a5ce234/evidence/runs/T-037/wisdom.md

---

## Before posting, you need to:

1. Post it in the Day 6 Discussion.
2. Note: the plan was to show Codebase Wisdom on the excess-shelter ticket (T-012), but there is no `wisdom.md` for T-012, so this post uses T-004. If the challenge specifically wants a ticket revised after the investigation, run Codebase Wisdom on the next engine ticket, edit the issue with what it found, save the result as that ticket's `wisdom.md`, and add a link here.
