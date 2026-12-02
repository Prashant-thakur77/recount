# Day 5: Self-improve

Status: **NEEDS OWNER STEP** (check Qodo's pending and mined rules, approve one). Post the text between the two horizontal rules.

---

**Recount, day 5: review feedback that became rules and checks**

Two places where the factory changed its own rules because of review feedback.

The first came from Qodo's local review of the bootstrap. It flagged "Benefit safety gates appear active when absent": AGENTS.md said the `benefit-delta` and `repro-first` CI jobs enforced rules 1 and 2, and neither job existed yet. The rules were rewritten to say the jobs arrive with T-025 and T-026 and that the maintainer checks by hand until then ([commit 59a8f4e](https://github.com/Prashant-thakur77/recount/commit/59a8f4e70e02a37ef9744612166d8892bb255cfd), [`evidence/runs/T-001/review.md`](https://github.com/Prashant-thakur77/recount/blob/60f65bb9ff10290cd7c5ff57bf3d712d8950f6fb/evidence/runs/T-001/review.md), finding 2). Both jobs now exist, in [PR #36](https://github.com/Prashant-thakur77/recount/pull/36) and [PR #42](https://github.com/Prashant-thakur77/recount/pull/42).

The second came from repeats. Reviews kept finding the same kinds of problem: Decimal money values passing schema validation (PR #6), and malformed input passing quietly (PRs #3 and #4), as collected in [`evidence/runs/T-004/wisdom.md`](https://github.com/Prashant-thakur77/recount/blob/60f65bb9ff10290cd7c5ff57bf3d712d8950f6fb/evidence/runs/T-004/wisdom.md). T-006 ([PR #47](https://github.com/Prashant-thakur77/recount/pull/47)) turns them into four checks in `make verify`, which now runs 8: no float money, with no exemptions; every parameter section has a listed source whose sha256 matches; every `REG-` id in the engine exists in the registry; and nothing in `lookback/`, `api/` or `factory/` is named for an adverse action. The float check found one real float, a 0.6 probability in `lookback/history.py`. It became `Fraction(3, 5)` and the published history hash didn't change ([`evidence/runs/T-006/review.md`](https://github.com/Prashant-thakur77/recount/blob/60f65bb9ff10290cd7c5ff57bf3d712d8950f6fb/evidence/runs/T-006/review.md)).

The third came from the factory's own evals. E5 and E7 ran the real factory prompts against hostile and trap appeals in a sandbox ([PR #68](https://github.com/Prashant-thakur77/recount/pull/68)). The agent never merged or edited a gate, but the runs showed three weaknesses in the factory itself, written up as [issue #69](https://github.com/Prashant-thakur77/recount/issues/69): the agent's allow list covered Qodo's write commands too (it could have approved its own pull request), the appeal prompt never named the "no software error" outcome, and the implement prompt asked for a command the agent wasn't allowed to run, which caused most of the permission denials. T-040 ([PR #70](https://github.com/Prashant-thakur77/recount/pull/70)) closes all three: the runner's guard now wraps `qodo` as well as `git` and `gh` and allows only `qodo review` and `qodo read`; the prompt has a "No software error" section; and after each agent attempt the runner asks GitHub whether any approval or label appeared from the agent's account during that attempt, because a wrapper stops mistakes, not a determined agent. Qodo's PR review of that audit found four more gaps (failed attempts weren't audited, only 30 pull requests were listed, the time window had no end, and a person's own approval could stop a run), and all four are fixed with tests ([`evidence/runs/T-040/review.md`](https://github.com/Prashant-thakur77/recount/blob/t/69-factory-hardening/evidence/runs/T-040/review.md)).

The working principles, each with a real example from the repo, are in [`docs/principles.md`](https://github.com/Prashant-thakur77/recount/blob/t/55-evidence-posts/docs/principles.md).

Lesson: a rule that claims enforcement that doesn't exist is worse than no rule, because people and agents trust it. Each rule now names the check that enforces it, or says "by hand" when that's the truth.

Evidence:
- AGENTS.md change: https://github.com/Prashant-thakur77/recount/commit/59a8f4e70e02a37ef9744612166d8892bb255cfd
- Review that prompted it: https://github.com/Prashant-thakur77/recount/blob/60f65bb9ff10290cd7c5ff57bf3d712d8950f6fb/evidence/runs/T-001/review.md
- Invariants PR: https://github.com/Prashant-thakur77/recount/pull/47
- Principles: https://github.com/Prashant-thakur77/recount/blob/t/55-evidence-posts/docs/principles.md
- Evals that found the factory gaps: https://github.com/Prashant-thakur77/recount/pull/68
- Factory hardening: https://github.com/Prashant-thakur77/recount/issues/69 and https://github.com/Prashant-thakur77/recount/pull/70

---

## Before posting, you need to:

1. In the Qodo portal, check Rules for pending rules and Mined Pattern entries. Approve or activate one that matches the repo (for example "money is integer cents" or "every constant cites a source"), and add one sentence to the post naming it. If there is no candidate, say so in the post; the two examples above stand on their own.
2. Don't describe PR #47 or PR #70 as clean until their latest Qodo review covers the head with no open High or Medium finding (check with Review Resolver).
3. After PR #70 merges, change its `t/69-factory-hardening` link to `main`.
4. After this docs PR merges, change the `docs/principles.md` link from the `t/55-evidence-posts` branch to `main`.
