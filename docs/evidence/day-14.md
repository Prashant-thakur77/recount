# Day 14: Workflow

Status: **INCOMPLETE**. Missing: the Qodo Workflow and approval guards in the portal, the written predictions, two test PRs, the label and PR Triage captures, and the diagram update. The repository side exists (the proof card's autonomy levels use the same guarded paths). The text below is a skeleton.

---

**Recount, day 14: a Qodo workflow with approval guards on the engine**

The workflow: when a PR has no findings at Medium or higher, in all categories and finding types, Qodo adds its approved label. Approval guards cover `engine/**`, `reference/**`, `lookback/**`, `api/auth/**`, `.github/workflows/**` and `evals/answer_keys/**`. Guards override workflows, so a PR that touches those paths never gets the label or an automatic approval.

The same paths are guarded inside the repository. The proof card ([`factory/autonomy.py`](https://github.com/Prashant-thakur77/recount/blob/edfed969edc86d868d2cbb0cb8cc760cb04cf462/factory/autonomy.py), [PR #36](https://github.com/Prashant-thakur77/recount/pull/36)) rates every PR HANDS-OFF, SUPERVISED or BLOCKED, and a change to a guarded path is at least SUPERVISED. Levels only go up.

Predictions, written before either PR was opened:
- A UI copy fix under `web/`: [prediction: proof card HANDS-OFF; Qodo label added if no Medium finding].
- An engine fix under `engine/`: [prediction: proof card SUPERVISED; guard holds it; no label].

What happened: [label or no label on each PR, links, the PR Triage view, and whether each prediction held].

Lesson: [one sentence].

Evidence:
- Workflow and guards: [portal screenshot]
- PRs: [two links]
- Diagram with the guard box no longer planned: [link]

---

## Before posting, you need to:

1. In the Qodo portal (admin): Workflows → New workflow, scoped to this repository. If: no findings at Medium or higher, all categories and finding types. Then: add the Qodo approved label.
2. Add the approval guards listed above (keep any existing ones).
3. Write your predictions for both PRs first, then open two real PRs: a small UI copy fix and a small engine fix.
4. Capture the label (or its absence) and the PR Triage view for each.
5. In `docs/factory.mmd`, change the "Qodo approval guards (planned, SPEC 8.5)" box to point at the real configuration, and update its test ref.
6. If the portal blocks Workflows for your account, keep this day INCOMPLETE, post the blocker with a screenshot, and don't describe a configuration you couldn't make.
