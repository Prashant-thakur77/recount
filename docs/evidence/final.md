# Final: Finalise

Status: **INCOMPLETE**. Done: the fresh appeal (T-038, constructed appeal A-022) has run from intake to a lookback preview ([issue #67](https://github.com/Prashant-thakur77/recount/issues/67), [PR #71](https://github.com/Prashant-thakur77/recount/pull/71)). It stops at `guard` by design until you merge its two fix PRs. Also done: three clean-checkout runs of the README by fresh agent sessions (T-041, [issue #72](https://github.com/Prashant-thakur77/recount/issues/72), [PR #73](https://github.com/Prashant-thakur77/recount/pull/73)). The demo video is built from the repository ([PR #75](https://github.com/Prashant-thakur77/recount/pull/75), `video/build.sh`). Missing: your merges to `main`, the non-preview A-022 lookback after them, and the video's upload. Brackets mark those parts.

---

**Recount: a won SNAP appeal becomes a failing test, a guarded fix, and a search for everyone else the bug under-paid**

Repository: https://github.com/Prashant-thakur77/recount
Live: https://wtj22yx2vawpnirdv65en7apim0nxqiy.lambda-url.us-east-1.on.aws/ (Reliability page at `#/reliability`)
Demo video: [YouTube link after your upload] (3:35; every figure in it is read from `video/figures.json`, which `video/figures.py --check` ties to committed files)

How it works, in five lines:
1. A won fair-hearing decision becomes a GitHub issue with numbered acceptance criteria.
2. The factory's runner claims it, investigates with Codebase Wisdom, and pushes a failing reproduction test before any fix (Red Before Green).
3. The fix passes the local Qodo review gate, then a PR with Qodo's review, Review Resolver, CI (including `benefit-delta` and `repro-first`) and a proof card. A person merges.
4. The lookback replays past determinations with the fixed engine and an independent reference engine, and proposes favour-only remedies inside the restoration window.
5. Nothing in the system can lower a benefit, create a debt or close a case. Over-paid and unsettled cases go to a person.

The numbers (each from a committed file):
- Engine vs USDA's own calculated benefits, 44,275 FY2024 QC cases: exact match 91.72% before the shelter fix, 96.37% after; within $5, 99.99% ([`evals/results/e1.json`](https://github.com/Prashant-thakur77/recount/blob/60f65bb9ff10290cd7c5ff57bf3d712d8950f6fb/evals/results/e1.json), [`evals/NEGATIVE_RESULTS.md`](https://github.com/Prashant-thakur77/recount/blob/60f65bb9ff10290cd7c5ff57bf3d712d8950f6fb/evals/NEGATIVE_RESULTS.md)).
- Lookback for the constructed appeal A-001, on a simulated FY2024 issuance history: 531,379 determinations replayed, 4,203 other households under-paid, $30,526 that would be restored to them, 72 inconclusive, 0 adverse actions ([`evidence/runs/A-001/lookback.json`](https://github.com/Prashant-thakur77/recount/blob/a3a370fba16dd0cc2bcdcb51182d1de5fe2bec1e/evidence/runs/A-001/lookback.json)). This is also a preview until its fix (PR #24, PR #26) is merged.
- The fresh appeal A-022 (T-038): a homeless household whose verified shelter costs the engine ignored, issued $212 a month instead of $272. The bisect names `engine-v0.2.0` as the release that issues $212, and `engine-v0.3.0` gives $272. The lookback replayed 531,380 determinations for 44,282 households: the appellant is owed 8 months × $60 = $480, and **no other household** in the FY2024 history was under-paid by this error, which is reported as found. 0 adverse actions. It is a labelled preview, because the fix isn't merged yet ([`evidence/runs/A-022/lookback.json`](https://github.com/Prashant-thakur77/recount/blob/a3a370fba16dd0cc2bcdcb51182d1de5fe2bec1e/evidence/runs/A-022/lookback.json), [`evidence/runs/T-038/end-to-end.md`](https://github.com/Prashant-thakur77/recount/blob/a3a370fba16dd0cc2bcdcb51182d1de5fe2bec1e/evidence/runs/T-038/end-to-end.md)). [After your merge: the non-preview run's numbers and the appeal's `remedy-proposed` entry.]

The reviewed PRs: [PR #60](https://github.com/Prashant-thakur77/recount/pull/60) and [PR #63](https://github.com/Prashant-thakur77/recount/pull/63), the A-022 fix: red test first, Qodo review, the engine-vs-reference gate red on #60 until the separate reference fix in #63. The appeal itself is [PR #71](https://github.com/Prashant-thakur77/recount/pull/71): its state machine records `merged` only when GitHub confirms that a person merged every fix PR, and the lookback checks that again before proposing anything.

Setup guide: the README's "Prerequisites" and "Run it" sections. Clean-checkout runs by fresh agent sessions that were told only to clone and follow the README: the [first](https://github.com/Prashant-thakur77/recount/blob/1853320/evidence/runs/T-041/clean-checkout-1.md) passed every step but found six gaps, which T-041 fixed; the [second](https://github.com/Prashant-thakur77/recount/blob/1853320/evidence/runs/T-041/clean-checkout-2.md) and [third](https://github.com/Prashant-thakur77/recount/blob/1853320/evidence/runs/T-041/clean-checkout-3.md) passed every step after the fix, including the README's example request (ELIGIBLE, $673).

Rules and evidence: [AGENTS.md](https://github.com/Prashant-thakur77/recount/blob/60f65bb9ff10290cd7c5ff57bf3d712d8950f6fb/AGENTS.md), [`docs/principles.md`](https://github.com/Prashant-thakur77/recount/blob/t/55-evidence-posts/docs/principles.md), and one evidence post per day in [`docs/evidence/`](https://github.com/Prashant-thakur77/recount/tree/t/55-evidence-posts/docs/evidence).

What it doesn't do: it isn't an eligibility determination system or legal advice, and every household in the demo is constructed or de-identified public data.

---

## Before posting, you need to:

1. Merge the stacks to `main` as merge commits: each pull request into its own base, from the top of each stack down, then PR #3 into `main` (one CI run on the whole tree, which `main`'s protection requires). The side stacks were chained so these merges have no conflicts. #68 stays open (needs-human). Then add `benefit-delta` and `repro-first` as required checks on `main`.
2. After #60 and #63 are merged: record the merge on the A-022 appeal (`Appeal.move("<your login>", "merged", evidence={"prs": [60, 63], "merged_by": "<your login>"})`), then run `make lookback-proposed APPEAL=A-022 RELEASES="engine-v0.2.0 engine-v0.3.0" FIXED=engine-v0.3.0`, and fill the bracket in the A-022 line.
3. Optional: have another person follow the README from a clean checkout too; the three runs so far were fresh agent sessions on one machine where uv's Python and Playwright's Chromium were already cached.
4. Upload `video/out/recount.mp4` (built by `bash video/build.sh`, PR #75) to YouTube with `video/out/DESCRIPTION.md` and `video/out/recount.srt`, and add its link. The README, this post, the Day 15 post and the video state the same numbers (`figures.py --check`).
5. Change the `t/55-evidence-posts` links to `main` once this docs PR is merged, and the commit links to `main` where the files have landed.
6. Post the final submission before midnight Pacific at the end of 2 Dec 2026 (13:30 IST on 3 Dec), and keep the repository public and reachable afterwards.
