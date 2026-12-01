# T-010 local Qodo review (quality gate)

Ticket: https://github.com/Prashant-thakur77/recount/issues/17. The review excluded the binary tech doc PDF by pathspec (the reviewer cannot read binaries).

Loop 1: 5 findings.

| Finding | Level | Outcome |
|---|---|---|
| QC extract could be committed to git | action required | Not reproducible: `.gitignore` line 24 holds `data/qc/raw/` since T-001; `git check-ignore -v data/qc/raw/qc_pub_fy2024.csv` prints `.gitignore:24:data/qc/raw/` |
| Tech doc PDF is absent from the repo | action required | Not reproducible: the PDF is committed (`git ls-files data/sources/usda/FY-2024-Tech-Doc.pdf`); the reviewer's snapshot omits binaries. Its Appendix F text is committed and tested against it |
| QC header check skips without download | remediation recommended | Fixed: the published file's header line is committed (`data/qc/qc_pub_fy2024.header.csv`) and the column test always runs; a second test checks it equals the downloaded file's header |
| FY2024 reference calculations crash | action required | Real. The fix is in `reference/`, and rule 4 forbids changing both engines in one PR, so it is a separate ticket and PR stacked directly on this one |
| A failed download can corrupt the CSV | remediation recommended | Fixed: unpacked to a temp file and swapped in; a test shows a failed unpack keeps the previous good copy |

No finding was dismissed.

## Data

- QC zip SHA-256 `b8b29b8593f78aa51c48332c47d2d92fa5bbecf5346570acb45e26f2d9ebd2b5` (5,634,728 bytes): 44,891 units, 1,177 columns. Unpacked CSV SHA-256 `e871a8e9caca0be72e2003b09bdf71e1d020984b52289d2b74c4c6b88c4f793b`.
- Tech doc SHA-256 `d222c7ae7762df5cd4935a9f0dbb303852728282ecac21debe08a94ef8acbb06`.
- FY2024 parameters match the tech doc and the CBPP cross-check in SPEC 4.3 ($198/$208/$244/$279 standard deductions, $672 cap, $766 maximum for 3, $23 minimum, $2,750/$4,250 assets, $179.66 homeless).

## PR review (Qodo)

| Finding | Outcome |
|---|---|
| 2024 reference calculations crash (`engine/params/fy2024.json`) | No change here, by design. AGENTS.md rule 4 keeps `engine/` and `reference/` out of the same pull request, so the reference fix is PR #20 (T-010b, `t/19-reference-null-cap`): a failing test first (`reference/test/fy2024.test.ts`), then `reference/src/tables.ts` checks for a null cap before comparing or calling `BigInt`. PR #20 is stacked on this branch. |
| Some FY2024 deduction values are not checked against their page (`tests/params/test_fy2024_params.py`) | Fixed. `test_every_deduction_and_asset_value_is_printed` checks the standard deduction rows for 3, 4 and 5 people, the homeless shelter deduction row (179.66) and both asset limits ($2,750 and $4,250) against the text of their cited pages. |
| Validation accepts crashing cap settings (`engine/params/schema.json`) | Fixed. `allotment_table` requires `each_additional_through_size` and `size_18_and_over` to be both integers or both null. Test: `test_the_large_household_cap_fields_are_set_together` (both mixes, FY2024 and FY2027). |
| Rebuilds can swap income limit tables (`tools/params/appendix_f.py`) | Fixed. Each table is read only up to its `Source:` note or the next `Table` heading, and the size rows must be consecutive. Tests: `test_a_table_missing_its_rows_never_takes_the_next_tables_rows` (F.1 rows removed from the stored extract now fails instead of reading F.2) and `test_rows_must_follow_each_other_without_a_gap`. `python -m tools.params.appendix_f check` still matches. |
| FY2027 validation weakened by the shared schema relaxation (`engine/params/schema.json`) | Fixed. A top-level `if fiscal_year == 2024 / else` keeps the large-household cap and the 165% table required as numbers and objects in every other year; only FY2024, whose Appendix F prints neither, may leave them null. Test: `test_only_fy2024_may_leave_out_what_its_source_does_not_print`. |

Failing tests were committed first, then the fix. `make lint`, `make test` (Python), `make verify` clean. No engine output changed: `fy2024.json` and `fy2027.json` are unchanged and still validate.

## PR review round 2 (Qodo)

| Finding | Outcome |
|---|---|
| 2024 reference calculations crash (`engine/params/fy2024.json`), raised again | No change here, by design (AGENTS.md rule 4: `engine/` and `reference/` never change in the same pull request). The reference fix is PR #20 (`t/19-reference-null-cap`, stacked on this branch): failing test `20dbbca` (`reference/test/fy2024.test.ts`), then fix `c7cfb87` in `reference/src/tables.ts`, which checks for a null cap before comparing it with the household size or calling `BigInt`. On that branch the reference tests pass (31 of 31) and engine and reference agree. |
