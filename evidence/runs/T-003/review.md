# T-003 local Qodo review (quality gate)

Ticket: https://github.com/Prashant-thakur77/recount/issues/5
Command: `qodo review --base origin/t/1-repo-bootstrap --ticket <issue #5> --context-file <decisions> --extended` (Qodo CLI 2.9.1). Loops 6 to 8 excluded the binary memo PDF by pathspec, because the reviewer cannot read binaries and their omission blocked an incremental baseline.

## Loops

| Loop | Result | Trace |
|---|---|---|
| 1 | 4 new | 89f781be92ff52a7027f4432dd67c69b |
| 2 | 3 new | dcaf411ed62408c187d1b71ad653230f |
| 3 | 2 new | 05e482cfe252cc50006fffcf3ee25fb9 |
| 4 | 4 new | bcf7cee5b4ba712f6cdc88c9902eb890 |
| 5 | 4 new | 4cacb39d4d8ce3602fbc3c5deab06111 |
| 6 | 2 new | 95d8378bd04ce9eb76673e6742d393c9 |
| 7 | 5 new, 2 still open | bc94c587beb32fe0578b4aab866f0ede |
| 8 | 0 new, 2 still open, 5 resolved | 79b6f162b602040805d34594c3ec0ce0 |

## Findings fixed

| Finding | Fix |
|---|---|
| Tables cite no URL or retrieval date | Every table `source` carries document, table, page, URL and retrieval date; the schema requires them |
| Page check accepts partial text matches | Each printed row is rebuilt from the JSON and must equal a whole line in that table's block |
| Wrong-area amounts can pass memo checks | Rows are rebuilt in the memo's column order and the column header line must match; a test proves a swapped column fails |
| Two parameter values skip the memo page test | `max_unit_size` and the 9-to-17 bound are parsed from the row labels and checked |
| Missing regional tables pass validation | The schema requires every area in every table; one test per table |
| Wrong table citations can pass the checks | Each check asserts the cited table title and that all areas of one printed table cite the same page |
| Missing rows can borrow another table's values (twice) | Rows must be eight consecutive lines starting under the table's own heading |
| Malformed amounts can be truncated | Amount tokens must be complete (`$205.6` is rejected, not read as `$205`) |
| Invalid source references pass validation | Test: every table's `source_id` is a key of `sources` |
| A missing label can swap deduction values | The split "48 States and" label must continue with "D.C." |
| Guam and Virgin Islands have no income limits of their own | Each income table has `contiguous`, `guam`, `virgin_islands`, `alaska` and `hawaii` entries; the three sharing the memo's one printed column say so in `printed_column` |
| Invalid source dates pass validation | The validator uses the format checker; an impossible date fails |
| Alaska allotments can swap areas | Allotment tables declare their printed column headings; the parser refuses a different header |

Three findings in loop 7 pointed at `docs/SPEC.md`. They came from comparing this branch, then based on an older T-001 head, against the newer one. After rebasing, this branch no longer touches the spec, and loop 8 reports them resolved.

## Still open in the local review, with my assessment

| Finding | Assessment |
|---|---|
| Memo PDF that the provenance and tests depend on is absent | Not reproducible. The PDF is tracked (`git ls-files data/sources/usda/fna.snap-cola2027.pdf`); the local reviewer's snapshot omits binary files, as its own text acknowledges. The PDF-dependent tests run in CI from a clean checkout, and the memo's text is committed beside it. |
| Guam and Virgin Islands have no income limits of their own | Stale. The finding quotes code that no longer exists (`contiguous_guam_vi`, `applies_to`); the current file has separate `guam` and `virgin_islands` entries, covered by `test_guam_and_virgin_islands_read_the_shared_printed_column`. |

Gate status: **NOT DONE** until the PR-side Qodo review, which clones the full repository, confirms these two. No finding was dismissed.

## Local checks

- `make lint`: ruff and mypy clean
- `make test`: 94 passed
- `make verify`: 3/3 invariants passed
- `python -m tools.params.cola_memo check`: parameters and memo text match the memo

## PR review (Qodo on GitHub, PR #6) and Review Resolver

The PR review of `3ab402d` (full repository, PDF included) completed with CI green. It did not raise the two locally open findings. That confirms the PDF one came from the local snapshot omitting binaries, and the Guam/VI one was stale. It raised two new findings, both fixed:

| Finding | Fix |
|---|---|
| Decimal money values pass schema validation | `tools/params/validate.py` adds a no-float check, because JSON Schema accepts `30600.0` as an integer; `make params` runs it; a test shows the schema alone accepts it and `validate_params` rejects it |
| A wrong fiscal year passes validation | `validate_params` requires `effective_from` = 1 October of the prior year and `effective_to` = 30 September of `fiscal_year`; one test per field |

Local review of these fixes (loop 9): 0 new; only the two artifacts above still listed.

Second PR review (`a831a9b`): one finding, "Malformed files crash the validator". Fixed: `validate_params` takes any JSON value and never raises, the date check runs only for an in-range non-bool year, and the CLI reports unreadable JSON. Tests cover each malformed shape. Local loop 10: 0 new.
