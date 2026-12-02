# Negative results

What the engine does not reproduce, from `evals/results/e1.json` (E1, USDA SNAP QC FY2024). Every number here is copied from that file; rerun `make eval` to regenerate it.

## E1, first run (before any fix): targets missed

- **Exact match: 91.7199%** of 44,275 compared units (weighted by `FYWGT`: 90.2243%). The declared target was 95% (`evals/TARGETS.md`, committed before the run). **Missed.**
- Within $5: 99.9932% (target 98%). Met.
- Every one of the 3,666 mismatches has a named cause whose mechanism E1 checks row by row (for example, USDA's earned deduction equals 20% of earnings rounded down and the engine's equals it rounded half up). The "unexplained" bucket is empty.

| Cause (first step where engine and USDA differ) | Units | Share of compared | What it means |
|---|---|---|---|
| Excess shelter deduction (half of income rounded twice) | 2,288 | 5.17% | **A real engine bug.** The engine rounds half of income before subtracting it from shelter costs; USDA rounds once, at the end. Double rounding takes up to $1 of deduction from the household. Fixed in T-012 (Red Before Green). |
| Earned income deduction rounding | 1,023 | 2.31% | USDA's file rounds the 20% deduction down; the engine follows 7 CFR 273.10(e)(1)(ii)(A) (50 cents and up round up). Matching USDA would **lower** benefits, which rule 1 forbids without a `reduces-benefit` ticket. Kept, and declared in advance. |
| Illinois standard deduction | 350 | 0.79% | Illinois lowers its standard deduction to pay for its standard medical deduction demonstration (tech doc Table III.4). A State waiver the engine does not model. |
| State standard medical deduction | 5 | 0.01% | States with a standard medical deduction (Table F.4). Not modelled. |

## E1 after T-012 (the shelter fix)

- **Exact match: 96.3704%** of 44,275 compared units (weighted: 95.0525%). The 95% target is now met unweighted and weighted.
- Remaining mismatches: 1,607, all with a checked mechanism. The excess shelter cause is gone.
- The earned-income rounding cause rose from 1,023 to 1,252 units. The 229 extra units had two differences that cancelled out: USDA's rounded-down earned deduction raised net income by $1 while the engine's double-rounded shelter deduction lowered it by $1. Fixing the shelter rounding exposed the earned-deduction difference. This is reported, not hidden: those households' benefits did not go down; the engine now gives them what the federal rule gives, which USDA's rounding-down convention does not.

## Units the engine does not compute at all

- Excluded before comparison: SSI-CAP standard benefit: 512, MFIP (Minnesota's own formula): 98.
- INCONCLUSIVE: 6 units (the child support exclusion is not modelled: 6).

## What this does not show

- E1 compares the engine with USDA's *constructed* benefit, which applies USDA's own conventions (whole dollars, rounding the earned deduction down). It does not show either one is what each State actually issued: `RAWBEN` differs from `FSBEN` in many units, and that is the QC error-rate story, not an engine check.

## E3: what the mutation eval does not show

From `evals/results/e3.json` (run `e3-r1`, `make e3`). Targets were declared in `evals/TARGETS.md` before the run.

- **B3 (fiscal-year rollover) was not run: INCOMPLETE.** The mutant needs last year's (FY2023) parameter table with a cited source. The repository has only FY2024 and FY2027 tables, the FY2023 COLA memo could not be downloaded from this environment (USDA and FNS returned HTTP 403), and AGENTS.md rule 3 forbids typing values from memory. B3 has no answer key and no result.
- **Only 3 of the 7 classes that ran under-pay anyone (B1, B4, B6).** B2, B5, B7 and B8, as SPEC 5.4 words them, only ever raise a benefit, so they produce no remedies by design; their precision and recall are n/a, and E3 only checks that each of their over-paid rows reached the caseworker queue with no action. The remedy side of the lookback is therefore tested on three bug classes, not seven.
- **Recall of 1.0 is close to guaranteed by the set-up, so it is weak evidence.** The answer key and the lookback use the same two engines as the truth (the TypeScript reference, and the Python engine at `engine-v0.2.0`, identical to the working tree's engine), and the as-of date puts every history month inside the restoration window. The key's code is independent of the lookback's, but its source of truth is not. E3 shows the replay, classification, envelope and ledger lose no row; it does not show that the correct engine is correct (E1 and E2 test that).
- **72 determinations per class are not scored.** The engine returns INCONCLUSIVE for them (the child support exclusion is not modelled), so neither the key nor the lookback can say whether the mutant harmed those households.
- **B5 barely touches the caseload:** 106 rows in 11 households, because few QC units take the homeless shelter deduction and report shelter costs.
