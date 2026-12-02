# Day 7: Review Resolver

Status: **READY**. Post the text between the two horizontal rules.

---

**Recount, day 7: Review Resolver on the benefit-delta PR**

[PR #36](https://github.com/Prashant-thakur77/recount/pull/36) adds the `benefit-delta` job and the proof card. I ran Review Resolver on Qodo's findings, read them with `qodo read pr-review-session findings`, and judged each one against the code. Nothing was dismissed and nothing was marked implemented by hand.

The review it read was of `b63ffce`, already stale against the head `eb0d2f5`, and the record says so. Three findings were open.

"Pull requests can fake the reduction gate" was valid. A `pull_request` workflow runs the PR's own copy of the workflow file. I hardened it in code (the gate code, corpus and golden answers come from the base checkout, and any change to the gates is flagged on the card), but only repository settings close it fully, so it went to `needs-human` with the exact settings to change.

"Proof cards can show forged pass rates" was valid and fixed. The harness now computes E1 itself from the head engine (44,275 compared, 96.3704%) and runs the PR's reference engine on trusted records (10,138 compared, 0 disagreements).

"Edited golden answers can appear correct" was valid and fixed. The head engine is judged against the base branch's golden answers, and any changed answer is listed and raises the card to SUPERVISED.

After the push I asked for a fresh `/review`. The review of the head `edfed96` completed with 0 open findings, and all 10 were re-attributed as implemented by Qodo itself.

Lesson: Resolver can be reading a review that is behind the head. Fix, push and ask for a fresh review rather than marking findings done yourself. Qodo's own re-attribution is then the evidence.

Evidence:
- PR: https://github.com/Prashant-thakur77/recount/pull/36
- Qodo review: https://github.com/Prashant-thakur77/recount/pull/36#issuecomment-7326308741
- Resolver record (bottom section): https://github.com/Prashant-thakur77/recount/blob/edfed969edc86d868d2cbb0cb8cc760cb04cf462/evidence/runs/T-025/review.md
- A finding left unchanged with its reason, on PR #24: https://github.com/Prashant-thakur77/recount/blob/60f65bb9ff10290cd7c5ff57bf3d712d8950f6fb/evidence/runs/T-012/review.md

---

## Before posting, you need to:

1. Post it in the Day 7 Discussion. No other owner step. (The repository settings listed under `needs-human` in PR #36 are a separate decision for you; they don't block this post.)
