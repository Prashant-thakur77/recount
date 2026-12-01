# Day 13: New skill

Status: **NEEDS OWNER STEP** (invoke the skill in a fresh session on a real engine change). The skill and one real run of it exist. Post the text between the two horizontal rules after filling the bracketed paragraph.

---

**Recount, day 13: a golden-household-check skill**

[PR #35](https://github.com/Prashant-thakur77/recount/pull/35) adds four skills under `.claude/skills/`: `golden-household-check`, `qc-fidelity`, `lookback-audit` and `snap-rules`. `golden-household-check` runs, in order: the repository invariants, the parameter source validator, the Python and TypeScript golden households, and the engine against the reference on the golden set plus a 10,000-household seeded corpus. It writes one JSON record, and it stops to ask when a result can't be trusted, for example a changed fiscal year that nothing calculates, or the two engines disagreeing.

Its real output on its own branch ([`evidence/runs/T-034/golden.json`](https://github.com/Prashant-thakur77/recount/blob/dd7baedc3bb34840feb999ed2659bd4e6ec21dae/evidence/runs/T-034/golden.json), commit `ced82db`): Python golden 37 passed, TypeScript golden 19 passed, engine vs reference 10,138 compared with 0 disagreements, nothing to stop and ask about, pass.

[Fresh session: the engine change it ran on (branch and ticket), the command or request you gave it, what it reported (link the saved JSON), and whether it read the skill correctly first time or needed a refinement and retry.]

Lesson: Qodo's PR review found "Golden checks pass with skipped cases". A skipped test isn't a passing household, but the first version counted it as one. Skipped, xfailed and xpassed pytest cases, and pending or todo vitest cases, now fail the check. The same review found that check inputs could run shell commands through the Makefile. That took two rounds to close, because the first fix introduced a parse-time expansion that the merge gate then caught ([`evidence/runs/T-034/review.md`](https://github.com/Prashant-thakur77/recount/blob/dd7baedc3bb34840feb999ed2659bd4e6ec21dae/evidence/runs/T-034/review.md)).

Evidence:
- PR: https://github.com/Prashant-thakur77/recount/pull/35
- Skill: https://github.com/Prashant-thakur77/recount/blob/dd7baedc3bb34840feb999ed2659bd4e6ec21dae/.claude/skills/golden-household-check/SKILL.md
- Output: https://github.com/Prashant-thakur77/recount/blob/dd7baedc3bb34840feb999ed2659bd4e6ec21dae/evidence/runs/T-034/golden.json
- Gate record: https://github.com/Prashant-thakur77/recount/blob/dd7baedc3bb34840feb999ed2659bd4e6ec21dae/evidence/runs/T-034/review.md
- [fresh-session output, once committed]

---

## Before posting, you need to:

1. Start a fresh agent session in a clean checkout of `t/28-skills` (or a branch on top of it).
2. Ask it to run the `golden-household-check` skill on a real engine change. One option: `TICKET=T-012` with base `origin/t/21-e1-qc-fidelity`, so the diff includes the shelter rounding fix in `engine/`. Pass the values through the environment, as the skill says.
3. Save the JSON it writes to `evidence/runs/T-034/fresh-session.json` (or similar) and commit it. If the session misreads the skill, refine `SKILL.md`, retry, and record both attempts.
4. Fill the bracketed paragraph.
5. PR #35 has 2 open Qodo findings ("New year tables can show the wrong year", "Failed checks leave no golden evidence"). Resolve them or mention them before calling the skill finished.
