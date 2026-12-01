---
name: qc-fidelity
description: Use when a change touches engine/ or engine/params/ (in particular FY2024 parameters, rounding or deductions), and for the nightly eval. Downloads the checksum-verified USDA SNAP QC FY2024 file, runs E1 (the FY2024 engine against USDA's calculated benefits) and compares the exact-match rate with evals/baseline.json. Pass means no drop from the baseline.
---

# QC fidelity (E1)

E1 asks whether the engine reproduces USDA's own calculated benefit (`FSBEN`) for every unit in the USDA SNAP Quality Control FY2024 public-use file. `evals/baseline.json` records the exact-match rate that later changes must not drop below. SPEC sections 8.2 and 9.

## When

- Any change to `engine/` or `engine/params/` (parameters, rounding, deductions, eligibility).
- Nightly (the planned `nightly-eval` job).

## Steps

1. **Download and verify.** `make qc-download`. It fetches the QC zip, checks its SHA-256 against `data/qc/CHECKSUMS` and unpacks `data/qc/raw/qc_pub_fy2024.csv` (not committed). If the checksum fails, stop and ask the maintainer; never edit `CHECKSUMS` to match.
2. **Map and run.** `unset VIRTUAL_ENV; uv run --frozen python -m evals.e1_qc_fidelity`. Each unit is mapped to an engine household with `data/qc/codebook_map.yaml`, run through the FY2024 engine and compared with `FSBEN`. The result goes to `evals/results/e1.json`: units compared, exact and within-$5 rates (unweighted and weighted by `FYWGT`), INCONCLUSIVE units by reason, and the mismatches counted by cause with up to three example households per cause (not every mismatched record).
3. **Read the mismatch causes.** `mismatch_causes` in `e1.json` names the first calculation step where the engine and USDA differ. Any `unexplained: ...` cause is new information: report it.
4. **Compare with the baseline.**

   ```bash
   uv run --frozen python - <<'EOF'
   import json
   base = json.load(open("evals/baseline.json"))
   now = json.load(open("evals/results/e1.json"))
   rate = now["unweighted"]["exact_match_rate"]
   same_data = now["data"]["sha256"] == base["data_sha256"]
   print(f"exact {rate} vs baseline {base['exact_match_rate']}; same data file: {same_data}")
   raise SystemExit(0 if same_data and rate >= base["exact_match_rate"] else 1)
   EOF
   ```

5. Copy the exact-match rate, the within-$5 rate and the baseline into the pull request's proof card (`QC fidelity: x% (baseline y%)`).

## Pass

- The data file's SHA-256 equals `data_sha256` in `evals/baseline.json`.
- `unweighted.exact_match_rate` in `evals/results/e1.json` is at least `exact_match_rate` in `evals/baseline.json`: **no drop from the baseline.**

## Stop and ask the maintainer when

- the download's checksum does not match, or the file cannot be fetched;
- the exact-match rate drops below the baseline: do not lower the baseline to go green (AGENTS.md process rule 5);
- matching USDA would lower any household's benefit (AGENTS.md rule 1, No Silent Reductions; for example USDA's rounding-down of the earned income deduction, see `evals/NEGATIVE_RESULTS.md`).

Raising the baseline after a real improvement is a separate, reviewed change: edit `evals/baseline.json` with the new rate, the date and the ticket, never in the same commit as the engine change.

Every number quoted in docs or posts comes from `evals/results/e1.json` (AGENTS.md honesty rules).
