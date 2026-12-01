# Eval targets, declared before the runs

Each target is committed before the eval it governs is first run, so the numbers cannot be chosen after seeing them. The git history is the evidence: this file's commit comes before the commit that adds the eval's results.

Dates in this file and the `recorded` date in `evals/baseline.json` are local dates in India Standard Time (UTC+05:30). A date that looks a day ahead in UTC is the same moment: `git log --date=iso` shows each commit's time with its offset.

## E1: does the engine reproduce USDA's calculated benefits? (QC FY2024)

Population: every unit in the USDA SNAP QC FY2024 public-use file, except MFIP units (`MN_FIP = 1`) and SSI-CAP units with standard benefits (`SSI_CAP` 2 or 3), which follow State formulas.

Declared before any E1 run, in commit "Declare the E1 targets before the first run" (committed 2026-12-02 02:16 IST, which is 2026-12-01 20:46 UTC, and pushed before the eval code existed):

- **Exact match** (engine allotment equals `FSBEN` to the cent) on at least **95%** of compared units, where "compared" means units the engine does not return as INCONCLUSIVE.
- **Within $5** on at least **98%** of compared units.
- **Every mismatch is assigned a cause**: the first calculation step where the engine and USDA's constructed values differ. No "unexplained" bucket above 1% of compared units.
- **The INCONCLUSIVE share is reported with its reasons**, never hidden by excluding those units from the denominator without saying so.

Named prior result (yardstick, not a target): 99.0% agreement on 42,327 FY2024 households in prior work.

Known before the run, and therefore not counted as a surprise either way: USDA's file rounds the 20% earned income deduction down ("rounded down", tech doc Chapter II), while the engine follows 7 CFR 273.10(e)(1)(ii)(A) (1 to 49 cents down, 50 to 99 cents up). Units where this changes the benefit are reported as their own cause. Changing the engine to match would lower benefits, which AGENTS.md rule 1 forbids without a `reduces-benefit` ticket and human approval.

## E2 to E7

Targets for E2 to E7 are added here, each in a commit before its eval's first run (SPEC section 9).
