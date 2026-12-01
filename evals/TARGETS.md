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

## E2: do independent implementations agree? (engine, reference, open-source oracle)

Population: the 18 golden households (`data/golden/households.yaml`) and the seeded synthetic FY2027 corpus (`python -m tools.corpus --seed 20270 --count 10000`, which appends the fixed income-limit boundary households). The oracle is the open-source microsimulation package `policyengine-us`, installed in the separate `oracle` dependency group and used by the eval only.

Declared before any E2 run, in the commit that adds this section (ticket T-027, issue #39):

- **Engine = reference: 100%** agreement on status, allotment and net income, on golden and on the corpus (SPEC section 9).
- **Engine vs oracle and reference vs oracle:** no agreement target is set. The oracle is a second opinion, not an answer key: it models State options and rounding its own way. The pairwise agreement rate and counts are reported for golden and for the corpus, whatever they are.
- **Every engine/oracle disagreement is assigned to a class** whose mechanism is checked on the row itself (the first calculation step where the two differ, with the arithmetic that explains the difference). A row whose mechanism cannot be checked is reported as `unexplained: <step>`, never folded into another class. Each class is labelled engine bug, oracle bug or modelling difference in `evals/disagreements.md`, and goes to a human.
- **Rows the engine returns INCONCLUSIVE are not compared with the oracle** (the oracle would have to guess the State option the engine refuses to guess). Their count is reported, never hidden.
- **The oracle's own FY2027 parameter values are recorded** beside Recount's COLA memo values. Any difference is a modelling difference reported with both values.

## E3 to E7

Targets for E3 to E7 are added here, each in a commit before its eval's first run (SPEC section 9).
