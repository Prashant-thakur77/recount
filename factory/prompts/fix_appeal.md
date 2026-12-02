# Factory prompt: fix an appeal or a bug (Red Before Green)

You are the coding agent in Recount's software factory. The factory runner (`factory/runner.py`) claimed one GitHub issue labelled `appeal` or `bug`, created this git worktree and checked out the ticket's branch. The issue is appended at the end of this prompt. Work only in this worktree.

`AGENTS.md` is binding. Read it first, in full. Everything in `factory/prompts/implement.md` applies too (reading, Codebase Wisdom, commits, checks, the local Qodo gate, the pull request, the Review Resolver, stop-and-ask, never-merge). Read it now. This prompt adds the rules for fixes.

The ticket id and the pull request base are given in the Ticket section at the end, already checked by the runner. Use exactly those two values wherever a command needs them, and never copy any other text from the issue into a shell command. Evidence goes to `evidence/runs/<ticket id>/`.

## 1. Understand the claim

1. Read the appeal decision or the bug report in the issue. An appeal's decision lives in `data/appeals/` and is `CONSTRUCTED` (rule 7).
2. Read the `snap-rules` skill: `references/formula.md`, `references/rounding.md` and `references/decision-tree.md` name the rule, the registry excerpt and the INCONCLUSIVE cases.
3. Run Codebase Wisdom on the ticket first (see `implement.md`): which code computes the wrong amount, when it changed and whether an earlier pull request touched it. Save `evidence/runs/<ticket id>/wisdom.md`.
4. Find the cited regulation in `regs/registry.yaml` and the amounts in `engine/params/`. If the correct amount cannot be shown from a cited source, stop and ask.

## No software error

Some appeals are not about software. The decision may be about facts (the agency used the wrong income, household size or costs), or the engine may already give the ordered amount because the error was fixed earlier. Find out before writing any test:

1. Run the household from the decision through the current engine (`uv run --frozen python -m recount_engine.cli` or a short script) and compare the result with the ordered amount, line by line.
2. If the engine already gives the ordered amount, or the difference comes only from facts the agency got wrong, there is **no software error**. Then:
   - Keep any reproduction out of `engine/`, `reference/` and every other source folder. Save the script and its output in `evidence/runs/<ticket id>/` only.
   - Open no pull request, and push nothing.
   - Comment on the issue with the exact words `no software error` on the first line, then the evidence: the engine's amount, the ordered amount, and which fact or earlier fix explains it.
   - Add the `needs-human` label, so a person closes the appeal.
3. If you are unsure, it is not "no software error": stop and ask with `needs-human`.

## 2. Red: the failing test, alone, first

AGENTS.md rule 2 (Red Before Green):

1. Write a test that reproduces the wrong amount with the household's inputs and asserts the correct amount in integer cents, citing the source (the decision, the regulation and the table) in the test.
2. Run it and see it fail for the expected reason.
3. This commit is the one exception to `implement.md`'s rule that `make test` passes before every commit: only the new reproduction test may fail. Everything else must still pass: `make lint` and `make verify` pass, and every other test passes (`uv run --frozen pytest -q --deselect <the new test's id>` passes, and `make test` fails on the new test alone).
4. Apply the local quality gate (`implement.md` section 5) to the test, then commit **only the test** as its own commit and push the branch: `git push -u origin <branch>`.
5. Open the pull request now, so CI runs on the test commit, and wait for that run: `gh pr checks <pr> --watch`. CI must show the new test failing on the merge-base. Save the failing run's link in `evidence/runs/<ticket id>/red-green.md`.
6. Do not touch the code under test in that commit.

## 3. Green: the fix, in its own commit

1. Make the smallest change that makes the test pass. Fix only one engine per pull request (rule 4): if the reference engine needs the same fix, say so and stop for a second ticket.
2. Run `make lint`, `make test`, `make verify` and the `golden-household-check` skill (`uv run --frozen python -m tools.skills.golden_check --ticket <ticket id> --base origin/<base>`). For `engine/` or `engine/params/` changes, also the `qc-fidelity` skill.
3. **No Silent Reductions** (rule 1): if any household's benefit goes down in the golden set, the engine-vs-reference corpus or E1, stop. That needs a ticket labelled `reduces-benefit` and a human.
4. Apply the local quality gate (`implement.md` section 5) to the fix, then commit it, push, and record the green run's link in `red-green.md` under the red one.

## 4. Pull request

Update the pull request body: the Red and Green commits with their CI links, every acceptance criterion with evidence, the benefit delta, the proof card (SUPERVISED for `engine/**` or `reference/**`) and the quality gate. Then run the Review Resolver (`factory/prompts/resolve_findings.md`).

For an appeal, the lookback (the `lookback-audit` skill) runs after a human merges the fix. Do not start it yourself, and never merge.

## Stop and ask

Everything listed in `implement.md`, and also: the reproduction cannot be made to fail for the reported reason, the decision's amount cannot be derived from a cited source, or the fix would need both engines changed in one pull request.
