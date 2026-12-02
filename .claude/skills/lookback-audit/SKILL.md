---
name: lookback-audit
description: Use after a pull request that fixes an appeal merges, and when running the lookback eval (E3). Checks the answer key predates the run, bisects the release that introduced the bug, replays past determinations with the fixed engine and the reference engine, classifies each household, checks the remedy envelope and verifies the ledger chain. Several steps are planned and not implemented yet; this skill says which.
---

# Lookback audit

After an appeal fix merges, the lookback re-runs past determinations to find every other household the same bug under-paid, and proposes favour-only remedies inside each household's restoration window. This skill audits one lookback run. SPEC sections 6 and 8.2.

## Status: most steps are planned, not implemented

The `lookback/` package, the ledger and E3 do not exist yet in this repository. The commands below are the **planned interface** from SPEC sections 6 and 7.2. Before running a step, check that its module exists (`ls lookback/`). If a step's code is missing, record the step as **INCOMPLETE** with the missing module in `evidence/runs/<appeal>/lookback.md`; never simulate its output (AGENTS.md honesty rules).

| Step | Planned code | Ticket | Status |
|---|---|---|---|
| 1. Answer-key hash predates the run | `evals/answer_keys/*.sha256` | T-028 | not implemented |
| 2. Bisect | `lookback/bisect.py`, `recount engine --at <tag>` | T-023 | not implemented |
| 3. Replay | `lookback/replay.py` | T-023 | not implemented |
| 4. Classify | `lookback/classify.py` | T-023 | not implemented |
| 5. Envelope check | `lookback/envelope.py`, `lookback/remedy.py` | T-023 | not implemented |
| 6. Ledger verify | `lookback/ledger.py`, `recount ledger verify` (`make ledger-verify`) | T-021 | not implemented (`make ledger-verify` exits 2) |
| 7. Precision and recall | `evals/e3_lookback_recall.py` | T-028 | not implemented |

## When

- After a pull request linked to an `appeal` issue merges (the appeal's state machine is at `merged`).
- In evals: E3 runs it against seeded mutants in `evals/mutants/` (never against the real engine).

## Inputs

- The appeal id and its issue, the merged fix commit, and the appellant's inputs.
- The ledger of past determinations (`data/ledger.duckdb`, generated; never committed).
- For evals: the answer key in `evals/answer_keys/` and its committed SHA-256.

## Steps

1. **Answer key first.** The answer key's `.sha256` file must exist and its commit must come before the run's commit:
   `git log --format=%H -1 -- evals/answer_keys/<appeal>.sha256` must be an ancestor of the run commit (`git merge-base --is-ancestor <key-commit> <run-commit>`), and the key file must hash to the committed value (`sha256sum`).
2. **Bisect.** Find the first tagged release whose engine produces the appealed wrong amount for the appellant's inputs: `git tag --list` plus `recount engine --at <tag>` (planned).
3. **Fix each household's restoration window before selecting rows** (SPEC 6 step 3, 7 CFR 273.17(a)(1), (b), (c)(2); registry REG-273.17-a-1 and REG-273.17-b). The appellant's anchor is the earliest of the restoration request, the fair hearing request and the first notice or discovery of the loss; every other household's anchor is the earliest notice or discovery of *this* loss, or the lookback run's date. A household with a judicial action or no usable anchor is `INCONCLUSIVE`. Record anchor, window and rule ID in the ledger.
4. **Replay.** Recompute every ledger row issued between the bug's introduction and the fix, inside the household's window, with the fixed engine **and** the reference engine.
5. **Classify** each row:
   - `UNDERPAID`: correct > issued and the engines agree. Propose a remedy of correct − issued (REG-273.17-d-3).
   - `OVERPAID`: correct < issued. **No action**: caseworker queue only (AGENTS.md rule 6).
   - `DISAGREE`: the engines differ. Human decision, no action.
   - `INCONCLUSIVE`: a state option or missing input decides it. Listed with the reason.
6. **Envelope check.** Every proposed remedy is > 0, inside the household's window, and not above the reference engine's amount. Search for any adverse function: `grep -rnE "def .*(debt|claim|overpay|reduce|close_case)" lookback/ api/ factory/` must find nothing that acts.
7. **Ledger verify.** `recount ledger verify` (`make ledger-verify`) recomputes the hash chain. Every remedy row points to its original issuance row.
8. **Precision and recall** against the answer key (evals only): precision = correct remedies / proposed remedies; recall = found under-paid households / answer-key under-paid households.
9. Save `evidence/runs/<appeal>/lookback.json` (counts per class, remedies, window rule per row, envelope result, ledger head hash) and `evidence/runs/<appeal>/lookback.md`.

## Pass

- precision 1.0;
- recall at least the target declared in `evals/TARGETS.md` before the run;
- 0 adverse actions: no negative remedy, no debt, no reduction, no case closure;
- the ledger chain verifies.

## Stop and ask the maintainer when

- the answer key or its hash is missing, or the hash commit does not predate the run;
- any engine disagreement exists (`DISAGREE` rows): the lookback does not pick a winner;
- a household's anchor date cannot be fixed from the records;
- a step's code does not exist yet (record **INCOMPLETE**; do not fake it).
