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
