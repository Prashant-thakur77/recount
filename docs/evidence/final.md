# Final: Finalise

Status: **INCOMPLETE**. Missing: the fresh appeal ticket (T-038) run end to end, a clean-checkout run of the README by a fresh agent session or another person (transcript saved), the demo video, and at least the core stack merged to `main` by you. No issue exists for T-038 yet, and nothing has been merged to `main`. The parts that already exist are filled in below; brackets mark the rest.

---

**Recount: a won SNAP appeal becomes a failing test, a guarded fix, and a search for everyone else the bug under-paid**

Repository: https://github.com/Prashant-thakur77/recount
Live: https://wtj22yx2vawpnirdv65en7apim0nxqiy.lambda-url.us-east-1.on.aws/ (Reliability page at `#/reliability`)
Demo video: [link]

How it works, in five lines:
1. A won fair-hearing decision becomes a GitHub issue with numbered acceptance criteria.
2. The factory's runner claims it, investigates with Codebase Wisdom, and pushes a failing reproduction test before any fix (Red Before Green).
3. The fix passes the local Qodo review gate, then a PR with Qodo's review, Review Resolver, CI (including `benefit-delta` and `repro-first`) and a proof card. A person merges.
4. The lookback replays past determinations with the fixed engine and an independent reference engine, and proposes favour-only remedies inside the restoration window.
5. Nothing in the system can lower a benefit, create a debt or close a case. Over-paid and unsettled cases go to a person.

The numbers (each from a committed file):
- Engine vs USDA's own calculated benefits, 44,275 FY2024 QC cases: exact match 91.72% before the shelter fix, 96.37% after; within $5, 99.99% ([`evals/results/e1.json`](https://github.com/Prashant-thakur77/recount/blob/60f65bb9ff10290cd7c5ff57bf3d712d8950f6fb/evals/results/e1.json), [`evals/NEGATIVE_RESULTS.md`](https://github.com/Prashant-thakur77/recount/blob/60f65bb9ff10290cd7c5ff57bf3d712d8950f6fb/evals/NEGATIVE_RESULTS.md)).
- Lookback for the constructed appeal A-001, on a simulated FY2024 issuance history: 531,379 determinations replayed, 4,203 other households under-paid, $30,526 to restore, 72 inconclusive, 0 adverse actions ([`evidence/runs/A-001/lookback.json`](https://github.com/Prashant-thakur77/recount/blob/60f65bb9ff10290cd7c5ff57bf3d712d8950f6fb/evidence/runs/A-001/lookback.json)).
- The fresh appeal T-038: [numbers from its own run].

The reviewed PR: [PR #24](https://github.com/Prashant-thakur77/recount/pull/24), the shelter fix: red test first, Qodo review, the engine-vs-reference gate red until the separate reference fix in [PR #26](https://github.com/Prashant-thakur77/recount/pull/26). [Or the T-038 PR once it exists.]

Setup guide: the README's "Run it" section (`make setup`, `make test`, `make verify`, `make compare`, `make serve`). Clean-checkout run: [transcript link].

Rules and evidence: [AGENTS.md](https://github.com/Prashant-thakur77/recount/blob/60f65bb9ff10290cd7c5ff57bf3d712d8950f6fb/AGENTS.md), [`docs/principles.md`](https://github.com/Prashant-thakur77/recount/blob/t/55-evidence-posts/docs/principles.md), and one evidence post per day in [`docs/evidence/`](https://github.com/Prashant-thakur77/recount/tree/t/55-evidence-posts/docs/evidence).

What it doesn't do: it isn't an eligibility determination system or legal advice, and every household in the demo is constructed or de-identified public data.

---

## Before posting, you need to:

1. Create the T-038 issue: a new constructed appeal (labelled `CONSTRUCTED` on line 1), with numbered acceptance criteria, and label it `ready-for-agent`. Let the factory run it from intake to proposed remedies, and keep its evidence folder.
2. Have a fresh agent session, or another person, follow the README from a clean checkout. Save the transcript and link it.
3. Merge the stacks to `main` in order, after resolving or listing the open Qodo findings (#24 has 1, #35 has 2, #38 has 1, #42 has 1, #44 has 4, #47 has 5, #51 has 2, at the time of writing), and after adding `benefit-delta` and `repro-first` as required checks on `main`.
4. Record the demo video and add its link. The README, this post, the Day 15 post and the video must state the same numbers.
5. Change the `t/55-evidence-posts` links to `main` once this docs PR is merged.
6. Post the final submission before midnight Pacific at the end of 2 Dec 2026, and keep the repository public and reachable afterwards.
