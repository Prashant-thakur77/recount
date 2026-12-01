# Day 18: Red build

Status: **NEEDS OWNER STEP** (post the `/checks` comment). The red and green CI runs, the commits and the record all exist. Post the text between the two horizontal rules after filling the bracketed paragraph.

---

**Recount, day 18: a red build from a real bug, and how it went green**

E1 found the bug: on 2,288 of 44,275 QC FY2024 cases, the engine rounded half of income to a whole dollar before subtracting it from shelter costs, and USDA rounds once ([issue #23](https://github.com/Prashant-thakur77/recount/issues/23)).

Red: commit [`8105dff`](https://github.com/Prashant-thakur77/recount/commit/8105dff92e0bfd773dc0190c83892d7248e19264) adds only the reproducing test. CI's `unit` job failed with `assert -119200 == -119300`, a deduction one dollar short ([run 46743079914](https://github.com/Prashant-thakur77/recount/actions/runs/46743079914/job/142985231710)). The other jobs passed.

Green: [`b93bae9`](https://github.com/Prashant-thakur77/recount/commit/b93bae9a25751eae8d3c12fc684b361c7cb5a114) rounds the excess shelter deduction once. E1 exact match went from 91.72% to 96.37% ([`evidence/runs/T-012/red-green.md`](https://github.com/Prashant-thakur77/recount/blob/60f65bb9ff10290cd7c5ff57bf3d712d8950f6fb/evidence/runs/T-012/red-green.md)).

The build then stayed red on purpose. The TypeScript reference still rounded the old way, so on [PR #24](https://github.com/Prashant-thakur77/recount/pull/24) the reference golden test (1 of 31) and `engine-vs-reference` fail. The rule that the two engines never change in one PR put the reference fix in [PR #26](https://github.com/Prashant-thakur77/recount/pull/26), where all six jobs pass ([run 46756494924](https://github.com/Prashant-thakur77/recount/actions/runs/46756494924)).

[/checks: the comment link, what Qodo's analysis said caused the failure, whether it matched the log line above, and what was handed to the agent.]

Since then, the `repro-first` job ([PR #42](https://github.com/Prashant-thakur77/recount/pull/42)) checks this automatically. Run against PR #24's history, it reports that the new test file fails on the merge-base ([`evidence/runs/T-026/sanity.md`](https://github.com/Prashant-thakur77/recount/blob/28125641f2cf7da1a314e1b33723233a5cfb3bba/evidence/runs/T-026/sanity.md)).

Lesson: not every red build should be fixed in the PR where it shows up. Here the red `engine-vs-reference` job was the two-engine gate doing its job, and the right move was a second, separate PR.

Evidence:
- Red run: https://github.com/Prashant-thakur77/recount/actions/runs/46743079914
- Green run (reference fix): https://github.com/Prashant-thakur77/recount/actions/runs/46756494924
- Commits: https://github.com/Prashant-thakur77/recount/commit/8105dff92e0bfd773dc0190c83892d7248e19264 then https://github.com/Prashant-thakur77/recount/commit/b93bae9a25751eae8d3c12fc684b361c7cb5a114
- Record: https://github.com/Prashant-thakur77/recount/blob/60f65bb9ff10290cd7c5ff57bf3d712d8950f6fb/evidence/runs/T-012/red-green.md
- A second red-first case (reference null cap): https://github.com/Prashant-thakur77/recount/actions/runs/46741251773 and https://github.com/Prashant-thakur77/recount/blob/60f65bb9ff10290cd7c5ff57bf3d712d8950f6fb/evidence/runs/T-010b/red-green.md

---

## Before posting, you need to:

1. On PR #24, post this comment (a test job, not lint, because `lint` is excluded in `.pr_agent.toml`):
   `/checks "https://github.com/Prashant-thakur77/recount/actions/runs/46743079914/job/142985231710"`
   Automatic checks feedback is off in `.pr_agent.toml` (`enable_auto_checks_feedback = false`), so the comment has to be posted by hand.
2. Compare Qodo's analysis with the job log (`assert -119200 == -119300` in `engine/tests/test_engine_shelter_rounding.py`) and note whether it identified the cause.
3. The fix already exists (`b93bae9`, then PR #26 for the reference). Say so in the bracketed paragraph instead of re-running a fix that is already in, or hand the analysis to the agent and link what it does.
4. Fill the bracketed paragraph with the comment link and the comparison.
