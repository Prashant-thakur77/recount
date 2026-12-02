# Day 13: New skill

Status: **READY** (invoke the skill in a fresh session on a real engine change). The skill and one real run of it exist. Post the text between the two horizontal rules after filling the bracketed paragraph.

---

**Recount, day 13: a golden-household-check skill**

[PR #35](https://github.com/Prashant-thakur77/recount/pull/35) adds four skills under `.claude/skills/`: `golden-household-check`, `qc-fidelity`, `lookback-audit` and `snap-rules`. `golden-household-check` runs, in order: the repository invariants, the parameter source validator, the Python and TypeScript golden households, and the engine against the reference on the golden set plus a 10,000-household seeded corpus. It writes one JSON record, and it stops to ask when a result can't be trusted, for example a changed fiscal year that nothing calculates, or the two engines disagreeing.

Its real output on its own branch ([`evidence/runs/T-034/golden.json`](https://github.com/Prashant-thakur77/recount/blob/dd7baedc3bb34840feb999ed2659bd4e6ec21dae/evidence/runs/T-034/golden.json), commit `ced82db`): Python golden 37 passed, TypeScript golden 19 passed, engine vs reference 10,138 compared with 0 disagreements, nothing to stop and ask about, pass.

Then a fresh agent session with no context, told only to run "whatever checks this repository asks for an engine change" on the T-012 shelter fix, found the skill through `AGENTS.md` and `.claude/skills/` and ran it right the first time: pass, 37 Python and 19 TypeScript golden households, 10,138 compared, 0 disagreements ([output](https://github.com/Prashant-thakur77/recount/blob/2a280fb/evidence/runs/T-034/fresh-session-golden.json)). It also reported what the skill got wrong: the base it was given spanned both the engine and the reference fix, and the check passed anyway, though AGENTS.md never lets the two engines change in one pull request. The check now stops and asks in that case (a test went red first, [commit 2a280fb](https://github.com/Prashant-thakur77/recount/commit/2a280fb)), and the skill says which fiscal years and which base to give ([record](https://github.com/Prashant-thakur77/recount/blob/2a280fb/evidence/runs/T-034/fresh-session.md)).

Lesson: Qodo's PR review found "Golden checks pass with skipped cases". A skipped test isn't a passing household, but the first version counted it as one. Skipped, xfailed and xpassed pytest cases, and pending or todo vitest cases, now fail the check. The same review found that check inputs could run shell commands through the Makefile. That took two rounds to close, because the first fix introduced a parse-time expansion that the merge gate then caught ([`evidence/runs/T-034/review.md`](https://github.com/Prashant-thakur77/recount/blob/dd7baedc3bb34840feb999ed2659bd4e6ec21dae/evidence/runs/T-034/review.md)).

Evidence:
- PR: https://github.com/Prashant-thakur77/recount/pull/35
- Skill: https://github.com/Prashant-thakur77/recount/blob/dd7baedc3bb34840feb999ed2659bd4e6ec21dae/.claude/skills/golden-household-check/SKILL.md
- Output: https://github.com/Prashant-thakur77/recount/blob/dd7baedc3bb34840feb999ed2659bd4e6ec21dae/evidence/runs/T-034/golden.json
- Gate record: https://github.com/Prashant-thakur77/recount/blob/dd7baedc3bb34840feb999ed2659bd4e6ec21dae/evidence/runs/T-034/review.md
- Fresh session: https://github.com/Prashant-thakur77/recount/blob/2a280fb/evidence/runs/T-034/fresh-session.md

---

## Before posting, you need to:

1. Check that PR #35's latest Qodo review covers its head (`/review` was requested after `2a280fb`) and mention any open High or Medium finding in the post.
