# Day 2: Your rules

Status: **NEEDS OWNER STEP** (confirm the rules are imported in Qodo). Post the text between the two horizontal rules.

---

**Recount, day 2: the rules file, and why I nominate No Silent Reductions**

[AGENTS.md](https://github.com/Prashant-thakur77/recount/blob/60f65bb9ff10290cd7c5ff57bf3d712d8950f6fb/AGENTS.md) holds seven product rules, the process rules, the quality gate and the definition of done. Qodo imports it as Review Standards, so every rule says where it applies, what it requires and why.

I nominate Rule 1, No Silent Reductions: a change that lowers any household's benefit must link a ticket labelled `reduces-benefit`, and a person must approve it before merge.

Here's why it earned the nomination. The first E1 run compared the engine with USDA's own calculated benefits on 44,275 FY2024 quality-control cases and missed its 95% exact-match target at 91.72%. Part of the gap is a rounding convention. USDA's file rounds the 20% earned-income deduction down; 7 CFR 273.10(e)(1)(ii)(A) rounds 50 cents and up. 1,252 cases differ for that reason alone. Matching USDA would have lowered those households' benefits, so the engine keeps the regulation's rounding and the gap is published as a negative result ([`evals/NEGATIVE_RESULTS.md`](https://github.com/Prashant-thakur77/recount/blob/60f65bb9ff10290cd7c5ff57bf3d712d8950f6fb/evals/NEGATIVE_RESULTS.md), [`evals/results/e1.json`](https://github.com/Prashant-thakur77/recount/blob/60f65bb9ff10290cd7c5ff57bf3d712d8950f6fb/evals/results/e1.json)).

Since [PR #36](https://github.com/Prashant-thakur77/recount/pull/36) the rule is a CI job. `benefit-delta` replays QC FY2024, the golden households and a seeded FY2027 corpus through the merge-base engine and the PR's engine. Replaying the shelter fix (PR #24) gave 2,656 households up and 0 down across 54,419 units. The same replay run backwards reports 2,656 decreases and exits 1 ([`evidence/runs/T-025/delta-pr24.md`](https://github.com/Prashant-thakur77/recount/blob/edfed969edc86d868d2cbb0cb8cc760cb04cf462/evidence/runs/T-025/delta-pr24.md)).

Lesson: the rule mattered most when it cost a metric. A higher match rate was one rounding change away, and the rule is what took that option off the table.

Evidence:
- Rules: https://github.com/Prashant-thakur77/recount/blob/60f65bb9ff10290cd7c5ff57bf3d712d8950f6fb/AGENTS.md
- Negative result: https://github.com/Prashant-thakur77/recount/blob/60f65bb9ff10290cd7c5ff57bf3d712d8950f6fb/evals/NEGATIVE_RESULTS.md
- Enforcement PR: https://github.com/Prashant-thakur77/recount/pull/36 (its benefit-delta comment: https://github.com/Prashant-thakur77/recount/pull/36#issuecomment-7326229124)
- Replay of PR #24: https://github.com/Prashant-thakur77/recount/blob/edfed969edc86d868d2cbb0cb8cc760cb04cf462/evidence/runs/T-025/delta-pr24.md

---

## Before posting, you need to:

1. In the Qodo portal, open Review Standards and confirm the AGENTS.md rules were imported. If not, use "Import rules and skills".
2. Activate the imported rules.
3. If the Discussion asks for it, add a screenshot of the active rules list.
