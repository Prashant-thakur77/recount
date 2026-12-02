# Day 4: Automatic first job

Status: **READY TO POST** once you have decided the one open question on PR #62 (see the last paragraph of the post). Post the text between the two horizontal rules.

---

**Recount, day 4: a runner that picks up tickets and never merges**

[`factory/runner.py`](https://github.com/Prashant-thakur77/recount/blob/85d6cdbcea915d7bc95fee4d78c1b3fc7d9b0749/factory/runner.py) ([PR #41](https://github.com/Prashant-thakur77/recount/pull/41)) polls open issues labelled `ready-for-agent` that a trusted author opened. It skips anything already claimed, blocked or with an open PR, claims one with `agent-working`, creates a worktree on `t/<issue>-<slug>`, and runs the factory's agent headless with the implement prompt, or the fix prompt for `appeal` and `bug` tickets. It allows two agent runs per claim. After that it adds `needs-human` and comments the blocker on the issue. It never merges: a guard runs before every command, and the agent's `git` and `gh` are wrappers that refuse a merge.

The dry run against the live repository listed 21 ready issues, skipped 17 with open PRs and found 4 eligible ([`dry-run.txt`](https://github.com/Prashant-thakur77/recount/blob/85d6cdbcea915d7bc95fee4d78c1b3fc7d9b0749/evidence/runs/T-035/dry-run.txt)). 60 tests in `tests/factory/test_runner.py` drive it through a fake shell that applies the same guard.

The first real run ([`run-1.md`](https://github.com/Prashant-thakur77/recount/blob/7552d9e/evidence/runs/T-035/run-1.md), full output in [`run-1.txt`](https://github.com/Prashant-thakur77/recount/blob/7552d9e/evidence/runs/T-035/run-1.txt)) picked [issue #61](https://github.com/Prashant-thakur77/recount/issues/61), a small ticket for `make runner` targets and a README section. Another agent was already working on #45 without a pull request yet, so #45 was labelled `agent-working` first and the runner skipped it. The runner claimed #61, made its worktree, ran the agent once and finished with [PR #62](https://github.com/Prashant-thakur77/recount/pull/62) open, CI green on both commits. The agent then stopped itself at the quality gate: Qodo's review of its last, evidence-only commit came back skipped, so no complete review covered the head. It added `needs-human` and wrote the question on the issue instead of claiming the gate was met. That is where I step in: deciding whether a skipped review of an evidence-only commit counts, and merging. Nothing was merged by the runner or the agent.

Lesson: the local review showed that a tool deny list isn't enough on its own. The agent could still run a merge inside a chained shell command that the deny list didn't match. The fix puts wrapper scripts for `git` and `gh` first on the agent's PATH, so `git merge` exits 97 before the real tool runs. The same review pointed out that issue text goes into the prompt and the appeal form adds `ready-for-agent` for anyone, so only issues opened by trusted authors are worked ([`evidence/runs/T-035/review.md`](https://github.com/Prashant-thakur77/recount/blob/85d6cdbcea915d7bc95fee4d78c1b3fc7d9b0749/evidence/runs/T-035/review.md)).

Evidence:
- PR: https://github.com/Prashant-thakur77/recount/pull/41
- Dry run: https://github.com/Prashant-thakur77/recount/blob/85d6cdbcea915d7bc95fee4d78c1b3fc7d9b0749/evidence/runs/T-035/dry-run.txt
- Gate record: https://github.com/Prashant-thakur77/recount/blob/85d6cdbcea915d7bc95fee4d78c1b3fc7d9b0749/evidence/runs/T-035/review.md
- Real run: https://github.com/Prashant-thakur77/recount/blob/7552d9e/evidence/runs/T-035/run-1.md and https://github.com/Prashant-thakur77/recount/blob/7552d9e/evidence/runs/T-035/run-1.txt
- The PR it opened: https://github.com/Prashant-thakur77/recount/pull/62

---

## Before posting, you need to:

1. On PR #62, decide whether Qodo's skipped review of the evidence-only commit counts as coverage, and say what you decided in one sentence in the post (it currently says that is where you step in).
2. Check that PR #62's latest Qodo review covers its head (a `/review` was requested after the last push).
