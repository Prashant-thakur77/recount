# T-011 local Qodo review (quality gate)

Ticket: https://github.com/Prashant-thakur77/recount/issues/21

| Loop | Result |
|---|---|
| 1 | 2 new |
| 2 | clean, 2 resolved |

| Finding | Fix |
|---|---|
| Target declaration date is later than today's date | The reviewer works in UTC: the declaration commit was 2026-12-02 02:16 IST, which is 2026-12-01 20:46 UTC. TARGETS.md now states both, and names the commit; that commit was pushed before the eval code existed |
| Mismatch causes are assigned by heuristic, so they may hide engine bugs | Each cause is named only after its mechanism is checked on the row; anything else is reported as `unexplained: <step>` (test). All 3,666 mismatches pass a mechanism check |

## Order of events (the evidence that targets came first)

1. `Declare the E1 targets before the first run`: committed and pushed to `t/21-e1-qc-fidelity` before `evals/e1_qc_fidelity.py` existed.
2. E1 code and its first results come in the next commit.

## Result

`evals/results/e1.json`: 44,275 units compared, exact match 91.72% (target 95%: missed), within $5 99.99% (target 98%: met). The largest cause, 2,288 units, is a real engine bug fixed in T-012.

## PR review (Qodo)

| Finding | Outcome |
|---|---|
| E1 ignores the codebook map it cites (`evals/e1_qc_fidelity.py`) | Fixed. Each variable in `data/qc/codebook_map.yaml` now carries `roles`, and E1 reads every column it uses (household fields, exclusions, weight, FSBEN and the mismatch-diagnosis values per engine line) by role from the map. `columns()` fails if a role is missing, repeated or unknown. Tests: `test_e1_reads_the_columns_the_codebook_map_names` (renaming FSEARN in a copy of the map changes the column read) and `test_the_map_names_every_column_e1_reads`. Value codes (CAT_ELIG 1 to 3, HOMEDED 3, SSI_CAP 2 or 3, MN_FIP 1) are described in the map's `use` text and applied in E1. |
| Engine regressions pass the baseline test (`tests/evals/test_e1_mapping.py`) | Fixed. `baseline_problems()` fails a report whose exact-match or within-$5 rate is below `evals/baseline.json` or whose data SHA-256 differs; `--baseline` makes the E1 command exit 1 on any of these. `test_the_current_engine_meets_the_baseline` recomputes E1 with the current engine (it skips only when the QC file is absent and `RECOUNT_REQUIRE_QC` is unset). A new CI job, `qc-fidelity`, downloads the checksum-verified file (cached by `data/qc/CHECKSUMS`), runs E1 with `--baseline` and runs `tests/evals` with `RECOUNT_REQUIRE_QC=1`. The job has not run on GitHub yet; its first run will show whether the QC download works from GitHub's runners. |
| Target declaration dates are in future (`evals/TARGETS.md`) | Not valid; dates unchanged. The targets commit `4ab4ee5` was made at 2026-12-02 02:16:10 +05:30 (2026-12-01 20:46 UTC) and E1 commit `22c7706` at 2026-12-02 02:24:06 +05:30, so the declaration precedes the first results and neither is in the future; the review compared an IST date with a UTC "today". TARGETS.md already gave both times; one sentence now says the file's dates and the baseline's `recorded` date are IST. |
| Unknown eligibility becomes a denial (`evals/e1_qc_fidelity.py`) | Fixed. A blank or `.` CAT_ELIG becomes `categorically_eligible=None`, so the engine returns INCONCLUSIVE rather than a definite denial; FSASSET is treated the same way (`assets_cents=None`). Tests: `test_unknown_categorical_eligibility_stays_unknown`, `test_recorded_categorical_eligibility_is_kept`. The FY2024 file has no blank CAT_ELIG or FSASSET values, so E1's numbers do not change. |
| Custom-input reports name the wrong file (informational) | Fixed. `data.file` is the name of the CSV actually read. Test: `test_the_report_names_the_file_it_read`. |

Failing tests were committed first, then the fix. E1 was re-run with `uv run --frozen python -m evals.e1_qc_fidelity --baseline evals/baseline.json` (exit 0): `evals/results/e1.json` is byte-identical (44,275 compared, exact match 0.917199, within $5 0.999932). `make lint`, `make test` (Python), `make verify` clean.

## PR review round 2 (Qodo)

| Finding | Outcome |
|---|---|
| Alaska units leave the E1 comparison (`evals/e1_qc_fidelity.py`) | Fixed. TARGETS.md declares only the MFIP and SSI-CAP exclusions, so an Alaska unit whose BENMAX matches no tier is no longer excluded: it stays in the population and is reported as INCONCLUSIVE with the reason "Alaska allotment area could not be matched from BENMAX", counted in the declared inconclusive share. Tests: `test_alaska_tier_is_matched_from_benmax` (updated to the new outcome) and `test_an_unmatched_alaska_unit_is_reported_as_inconclusive_not_excluded`. In the FY2024 file every Alaska unit matches a tier (0 unmatched), so E1's numbers do not change. |
| Inconclusive results can hide regressions (`evals/e1_qc_fidelity.py`) | Fixed. `baseline_problems()` also fails when fewer units are compared than the baseline's `compared` (44,275), so units turning INCONCLUSIVE cannot shrink the denominators unnoticed. Test: `test_fewer_compared_units_fail_the_baseline`. |
| Target declaration dates are in future (`evals/TARGETS.md`) | Not valid, as answered in round 1; dates left as they are. `4ab4ee5` is 2026-12-02 02:16:10 +05:30 (2026-12-01 20:46 UTC) and precedes the E1 commit `22c7706`; the review compares an IST date with a UTC day. TARGETS.md states that its dates are IST. |

Failing tests were committed first. E1 re-run with `uv run --frozen python -m evals.e1_qc_fidelity --baseline evals/baseline.json` (exit 0): `evals/results/e1.json` is byte-identical (44,275 compared, exact 0.917199, within $5 0.999932, 6 inconclusive). `make lint`, `make test` (Python, with `RECOUNT_REQUIRE_QC=1`), `make verify` clean.
