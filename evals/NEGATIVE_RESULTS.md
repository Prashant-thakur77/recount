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

The homeless under-payment above, reported as a candidate ticket, was fixed by T-013 (PR #60 engine, PR #63 reference). `evals/results/e2.json` records the run before that fix, and E2's engine model now includes the option.

## E3: what the mutation eval does not show

From `evals/results/e3.json` (run `e3-r1`, `make e3`). Targets were declared in `evals/TARGETS.md` before the run.

- **B3 (fiscal-year rollover) was not run: INCOMPLETE.** The mutant needs last year's (FY2023) parameter table with a cited source. The repository has only FY2024 and FY2027 tables, the FY2023 COLA memo could not be downloaded from this environment (USDA and FNS returned HTTP 403), and AGENTS.md rule 3 forbids typing values from memory. B3 has no answer key and no result.
- **Only 3 of the 7 classes that ran under-pay anyone (B1, B4, B6).** B2, B5, B7 and B8, as SPEC 5.4 words them, only ever raise a benefit, so they produce no remedies by design; their precision and recall are n/a, and E3 only checks that each of their over-paid rows reached the caseworker queue with no action. The remedy side of the lookback is therefore tested on three bug classes, not seven.
- **Recall of 1.0 is close to guaranteed by the set-up, so it is weak evidence.** The answer key and the lookback use the same two engines as the truth (the TypeScript reference, and the Python engine at `engine-v0.2.0`, identical to the working tree's engine), and the as-of date puts every history month inside the restoration window. The key's code is independent of the lookback's, but its source of truth is not. E3 shows the replay, classification, envelope and ledger lose no row; it does not show that the correct engine is correct (E1 and E2 test that).
- **72 determinations per class are not scored.** The engine returns INCONCLUSIVE for them (the child support exclusion is not modelled), so neither the key nor the lookback can say whether the mutant harmed those households.
- **B5 barely touches the caseload:** 106 rows in 11 households, because few QC units take the homeless shelter deduction and report shelter costs.

## E6: an LLM alone did better than expected

From `evals/results/e6.json` (200 QC FY2024 units, seed 302024; the LLM had no tools and no parameter tables). The expectations were declared in `evals/TARGETS.md` in the commit that added the prompt, before any model call.

- **LLM exact-cent match with `FSBEN`: 0.87** (174 of 200). The declared expectation was below 0.80. **Missed: the LLM did better than expected.**
- LLM within $5: 0.935 (187 of 200). The expectation was below 0.95; it held.
- The engine on the same units: exact 0.96 (192 of 200), within $5 1.0, mean absolute error 6 cents. The LLM: mean absolute error 425 cents, largest miss 36500 cents. The engine-over-LLM target (exact-match rate higher than the LLM's) is met, by 0.09.
- No LLM answer was unparseable.

What the 26 LLM misses look like (`llm_misses` in `e6.json`):

- 11 are off by $1 or less, 2 by more than $1 up to $5, 13 by more than $5.
- 9 answers pay nothing where USDA pays (`llm_pays_nothing_where_fsben_pays`); 7 of those 9 rows have `fsben_cents` 2300, the minimum benefit. These 9 are also the 9 units where the LLM would pay less than the engine.
- On the 8 sampled units where the engine differs from `FSBEN` (6 earned-deduction rounding, 2 Illinois standard deduction), the LLM matched `FSBEN` on 0.
- Reading the answers in `evals/e6/answers.jsonl`: unit 14629 used $1,421 as the six-person maximum allotment (FY2024's is $1,386 in `engine/params/fy2024.json`), and unit 42301 used $2,152 as the three-person gross income limit and found the household ineligible where USDA paid $365. The LLM's misses come from wrong figures and eligibility rules, stated with the same confidence as its correct answers, and it cites no source a reader could check.

What this does not show: one model, one prompt, one answer request per unit and 200 units. The rates carry the sampling error of 200 units, and another model, prompt or a tool that supplies the FY2024 tables could do better or worse.

How the calls were made (`answers_by_model`, `side_requests` and `run_caveats` in `e6.json`):

- `claude-opus-5-5` wrote all 200 scored answers, one session per unit (`calls_per_unit`: no unit had more than one).
- The CLI also sent a request of its own to `claude-haiku-5-5` in each of the 200 sessions. Its input was 263 to 278 tokens larger than the answer request's in every session, so the household facts most likely reached that model too. Nothing it returned is part of the answer or the score, but `prompt.md`'s "nothing else is sent" holds for the answer request only, and `only_model_id_called_once_per_unit` is false. The raw CLI responses are not committed (only their SHA-256), and they give the side request's token counts, not its content.
- The run's command did not exclude the CLI's settings files, so user-level settings could apply to each call; the user settings file on the machine that ran it sets the effort level `high` for `claude-opus-5-5`, and the CLI output does not record the effort used. The runner now passes `--setting-sources ""`, so a rerun will not load that file and may not match this run.
