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

## E2: the engine against an independent open-source oracle (FY2027)

From `evals/results/e2.json` (`make e2`, oracle `policyengine-us` 2.157.1, January 2027). Triage: `evals/disagreements.md`.

- The engine and the TypeScript reference agree on every household (golden 18 of 18, corpus 10,120 of 10,120). The oracle does not: **engine vs oracle agreement is 95.269%** of 7,715 compared corpus households (365 disagree) and 15 of 16 compared golden households (G06 disagrees).
- No target was set for the oracle, and none is claimed met. Every one of the 366 disagreements is explained by a mechanism checked on its row; none is an engine arithmetic bug.
- **The engine can under-pay a homeless household that also has shelter costs.** With the homeless flag set it ignores shelter costs, while 7 CFR 273.9(d)(6)(i) lets the household claim them if higher and verified. The oracle pays more on 98 such rows (77 plus 21 where rounding also differs; up to $701 a month) and finds 3 of them eligible where the engine does not. Recorded as a candidate ticket for a human, not fixed here.
- **The engine pays $205.66 of homeless deduction with no shelter costs entered** (38 rows, including golden G06, plus 2 where rounding also differs); the oracle requires costs above zero. A difference in what the flag means, kept and reported.
- 224 rows differ by $1 because the engine rounds each step to whole dollars and the oracle rounds once; 4 more by $1 because the oracle rounds sub-cent net income to the cent first.
- 2,405 corpus households are INCONCLUSIVE in the engine and are not compared at all.
