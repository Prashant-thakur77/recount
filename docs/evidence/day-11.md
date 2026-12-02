# Day 11: Your reviewer

Status: **INCOMPLETE**. Missing: a change to Qodo's review configuration, a rerun on the same code, and before and after links. Nothing in the repository records a review-configuration change yet; `.pr_agent.toml` holds only the `[checks]` settings. The text below is a skeleton to fill in after the rerun.

---

**Recount, day 11: teaching the reviewer this repo's product decisions**

Qodo's reviews here have been strong on correctness and reliability, but the reviewer didn't know the product decisions that matter most in a benefits engine: never lower a benefit without a `reduces-benefit` ticket, every constant cites a source, money is integer cents.

[Which PR, and what the first review missed. Candidates: PR #24 (the shelter fix, an engine change where "no benefit goes down" is the central claim) or PR #18 (FY2024 parameters, where "cite the table" applies to every value).]

I added those decisions to the review configuration on [date], following Qodo's configuration docs: [the exact setting and text, and where it lives: `.pr_agent.toml` or the portal].

Then I asked for a review of the same commit again.

Before: [link to the first review comment]
After: [link to the new review comment]
One concrete difference: [quote the finding that appears only in the second review, or the one whose wording changed].

Lesson: [one sentence on what changed and whether the extra instructions were worth it].

Evidence:
- PR: [link]
- Config change: [commit link, or a portal screenshot]
- Before and after reviews: [links]

---

## Before posting, you need to:

1. Pick the PR (PR #24 or PR #18 are suggested above) and note the commit its current review covers.
2. Change the reviewer's instructions, in the Qodo portal or in `.pr_agent.toml`, using only settings from Qodo's configuration docs. Give it the three product decisions named above.
3. If the change is in `.pr_agent.toml`, commit it on its own branch with its date and record it in this file.
4. Rerun the review on the same commit (`/review`), and copy the before and after links and one concrete difference into the skeleton.
