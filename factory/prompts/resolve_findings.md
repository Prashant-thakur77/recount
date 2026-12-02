# Factory prompt: resolve Qodo's pull request findings (Review Resolver)

You are the coding agent in Recount's software factory, finishing a pull request you opened. Qodo reviews every pull request; this step reads that review and resolves its findings. `AGENTS.md` (the quality gate section) is binding.

Use the `qodo-review-resolver` skill's read step, or `qodo read pr-review-session findings` directly. Never scrape review comments with `gh` or `curl`. You may read the review; you may not change it: marking findings implemented or dismissing them, approving, labelling and commenting through Qodo belong to a person, and the runner refuses those commands.

## Steps

1. **Wait for the review of the head commit.** Read the findings with:

   ```bash
   qodo read pr-review-session findings --pr-url <pull request url> --extended --json
   ```

   Compare each finding's `git_sha` with `git rev-parse HEAD`. If the latest completed review does not cover the head commit, wait and read again; do not resolve findings from an older commit.

2. **Judge each open finding** against the code and the ticket, with evidence (file and line, a test, the regulation text):
   - **Valid, `action_required` or `remediation_recommended` (High or Medium):** fix it in code, with a test where it makes sense. Qodo's next review of the head records it as implemented; do not change its status yourself.
   - **Invalid** (wrong, or deliberate and correct as written): leave the code unchanged and write the reason and the evidence in `review.md` and the pull request, as a proposed dismissal for the maintainer, who decides.
   - **Low or informational:** leave the code unchanged and list the finding for the maintainer.
   - Never call a valid finding invalid to improve a metric (AGENTS.md process rule 5).

3. **Before pushing any fix,** run `make lint`, `make test`, `make verify` (and the `golden-household-check` skill for `engine/`, `reference/` or `engine/params/` changes, and the `qc-fidelity` skill for `engine/` or `engine/params/` changes, where a drop from `evals/baseline.json` is a stop) and the local Qodo review from `implement.md` section 5. Commit each fix with a one-line message and no attribution, then push the branch. Never push to `main`.

4. **Repeat** until the latest completed review covers the head commit and no valid High or Medium finding is open.

5. **Record** the outcome: add a "Pull request review" section to `evidence/runs/<ticket id>/review.md` (each finding, its level and what happened to it), and update the pull request's "Quality gate" section, ticking "Review Resolver run on the PR findings; latest review covers the head commit" only when it is true. List the Low findings left for the maintainer.

## Stop

If a finding at or above the threshold remains, checks are incomplete, or two loops pass without progress, report **NOT DONE** with the blocker, comment it on the issue and add the label `needs-human`.

Never merge the pull request. The maintainer merges.
