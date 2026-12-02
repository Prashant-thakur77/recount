# Day 3: Backlog

Status: **READY**. Post the text between the two horizontal rules.

---

**Recount, day 3: the backlog is GitHub Issues, one branch and one PR per ticket**

Every change starts as an issue with a `Ticket:` line and numbered acceptance criteria. The branch is `t/<issue>-<slug>`, and the PR opens with `Closes #<issue>` and the same criteria, each ticked with its evidence.

The factory's runner reads the backlog itself. Its dry run against the live repository listed 21 open issues labelled `ready-for-agent`, skipped 17 that already had an open PR, found 4 eligible, and printed the claim, worktree and agent commands for #29 without running them ([`evidence/runs/T-035/dry-run.txt`](https://github.com/Prashant-thakur77/recount/blob/85d6cdbcea915d7bc95fee4d78c1b3fc7d9b0749/evidence/runs/T-035/dry-run.txt)).

One ticket, read back with its criteria: [issue #23](https://github.com/Prashant-thakur77/recount/issues/23), "Bug: excess shelter deduction is rounded twice (found by E1)". It says where it came from (2,288 of 44,275 QC FY2024 cases), quotes the rule, works one example ($1,193 deduction, $217 benefit) and lists six criteria. [PR #24](https://github.com/Prashant-thakur77/recount/pull/24) repeats all six with evidence: the red CI run, the fix file, the example test, a property test, the E1 rate change and the paired reference PR #26.

Lesson: every PR here is stacked on the one before it, and none targets `main` yet. GitHub only fills a PR's closing-issue references when it targets the default branch, so they were empty for every PR. Codebase Wisdom showed this before the runner was written ([`evidence/runs/T-035/wisdom.md`](https://github.com/Prashant-thakur77/recount/blob/85d6cdbcea915d7bc95fee4d78c1b3fc7d9b0749/evidence/runs/T-035/wisdom.md)). The runner now also matches the `t/<n>-` branch prefix and a `Closes #n` line, or it would have claimed tickets that already had work in flight. A test makes sure a PR for issue 66 doesn't block issue 6.

Evidence:
- Issues: https://github.com/Prashant-thakur77/recount/issues
- Example ticket: https://github.com/Prashant-thakur77/recount/issues/23 and its PR https://github.com/Prashant-thakur77/recount/pull/24
- Runner dry run: https://github.com/Prashant-thakur77/recount/blob/85d6cdbcea915d7bc95fee4d78c1b3fc7d9b0749/evidence/runs/T-035/dry-run.txt
- Runner PR: https://github.com/Prashant-thakur77/recount/pull/41

---

## Before posting, you need to:

1. Post it in the Day 3 Discussion. No other owner step.
