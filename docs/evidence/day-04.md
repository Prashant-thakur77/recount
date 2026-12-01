# Day 4: Automatic first job

Status: **INCOMPLETE**. The runner and a real dry run exist. Missing: a real (not dry) run of the runner on one small ticket, and the note of where you stepped in. The bracketed paragraph below is a placeholder for that.

---

**Recount, day 4: a runner that picks up tickets and never merges**

[`factory/runner.py`](https://github.com/Prashant-thakur77/recount/blob/85d6cdbcea915d7bc95fee4d78c1b3fc7d9b0749/factory/runner.py) ([PR #41](https://github.com/Prashant-thakur77/recount/pull/41)) polls open issues labelled `ready-for-agent` that a trusted author opened. It skips anything already claimed, blocked or with an open PR, claims one with `agent-working`, creates a worktree on `t/<issue>-<slug>`, and runs the factory's agent headless with the implement prompt, or the fix prompt for `appeal` and `bug` tickets. It allows two agent runs per claim. After that it adds `needs-human` and comments the blocker on the issue. It never merges: a guard runs before every command, and the agent's `git` and `gh` are wrappers that refuse a merge.

The dry run against the live repository listed 21 ready issues, skipped 17 with open PRs and found 4 eligible ([`dry-run.txt`](https://github.com/Prashant-thakur77/recount/blob/85d6cdbcea915d7bc95fee4d78c1b3fc7d9b0749/evidence/runs/T-035/dry-run.txt)). 60 tests in `tests/factory/test_runner.py` drive it through a fake shell that applies the same guard.

[After the real run: which ticket it picked, how many agent runs it took, the PR it opened (link), whether it hit `needs-human`, and where you stepped in.]

Lesson: the local review showed that a tool deny list isn't enough on its own. The agent could still run a merge inside a chained shell command that the deny list didn't match. The fix puts wrapper scripts for `git` and `gh` first on the agent's PATH, so `git merge` exits 97 before the real tool runs. The same review pointed out that issue text goes into the prompt and the appeal form adds `ready-for-agent` for anyone, so only issues opened by trusted authors are worked ([`evidence/runs/T-035/review.md`](https://github.com/Prashant-thakur77/recount/blob/85d6cdbcea915d7bc95fee4d78c1b3fc7d9b0749/evidence/runs/T-035/review.md)).

Evidence:
- PR: https://github.com/Prashant-thakur77/recount/pull/41
- Dry run: https://github.com/Prashant-thakur77/recount/blob/85d6cdbcea915d7bc95fee4d78c1b3fc7d9b0749/evidence/runs/T-035/dry-run.txt
- Gate record: https://github.com/Prashant-thakur77/recount/blob/85d6cdbcea915d7bc95fee4d78c1b3fc7d9b0749/evidence/runs/T-035/review.md
- [real run output: evidence/runs/T-035/run-1.txt once committed]

---

## Before posting, you need to:

1. Open one small ticket yourself (the runner only works issues from trusted authors) and label it `ready-for-agent`. A small UI copy or docs change keeps the first run short. The open ready issues without a PR are large.
2. Run `python -m factory.runner --once` (no `--dry-run`) on a machine with the agent CLI and `qodo` signed in. Save the output to `evidence/runs/T-035/run-1.txt` and commit it on the runner's branch.
3. Write down where you stepped in, if anywhere, and replace the bracketed paragraph.
4. Comment `/review` on PR #41: Qodo's latest review is of `2ffb997`, and the head is now `85d6cdb`.
