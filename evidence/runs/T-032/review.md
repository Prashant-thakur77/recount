# T-032 local Qodo review (quality gate)

Ticket: https://github.com/Prashant-thakur77/recount/issues/48

| Loop | Result |
|---|---|
| 1 | 5 new (1 action required, 4 recommended) |
| 2 | 1 new, 0 still open, 5 resolved |
| 3 | 0 new, 0 still open, 1 resolved: clean |

| Finding (loop 1) | Fix |
|---|---|
| Playwright test skips several E1 figures | The test now checks every cell of the measures table (value, target, met), every cause's households and share, each excluded count, the inconclusive count, share and reasons, and both regression floors against `e1.json` and `baseline.json`. It also checks the row counts, so an extra row fails |
| Raw results have no link, only a toggle | `GET /api/evals/files/{name}` returns a result file's exact committed bytes (tests compare byte for byte; only `evals/results/*.json` names are accepted). The page links to it. The disclosure is now labelled "Parsed values" and is not shown for an unparseable file |
| Readers miss E1's inconclusive share | Shown next to the count and reasons |
| Readers see only one regression floor | Both floors, exact match and within $5, are shown |
| Readers miss E1's weighted $5 rate | A row for the weighted within-$5 rate was added |

| Finding (loop 2) | Fix |
|---|---|
| Some listed results have broken raw links | The list and the download route use one name rule, and a test downloads every listed file |

Local: all pytest tests pass, 19 Playwright tests pass, ruff, mypy and verify 8/8 clean.

## Qodo PR review of 78dfc0c

Neither finding had been assessed in the local loops above, so both were fixed. Failing tests first in a88d41d (red), fixes in 0486892.

| Finding | Outcome | Tests |
|---|---|---|
| Baseline faults hide reliability data (43646444) | Fixed. `GET /api/evals` returns `baseline_error` with the reason (missing, unreadable, not valid JSON, not a JSON object) and still returns every result. Parsing is strict, so a result or baseline holding NaN, Infinity or a lone surrogate is reported for that file instead of failing the whole response. The page shows the reason where the floors would be | `test_a_baseline_fault_is_reported_and_the_results_still_served` (missing, broken, not an object), `test_a_good_baseline_has_no_error`, `test_a_result_json_cannot_serve_is_reported_not_hidden` (NaN, Infinity, lone surrogate), Playwright "a baseline fault and a refused name are shown, and the other results still are" |
| Result files with unusual names vanish from the API and page (fb43d673) | Fixed. Every `*.json` entry in `evals/results` is listed. Each entry carries a `download` URL (percent-encoded) or `download_refused` with the reason; names that are not valid UTF-8 or hold a control or non-printing character are listed and read but get no link. Symbolic links are listed with an error and never read or served. The download route serves only a name found in the listing, never a path built from the request | `test_a_result_with_an_unusual_name_is_listed_and_downloadable` (space, leading underscore, leading dot, parentheses, non-ASCII), `test_a_name_that_cannot_be_served_is_listed_as_refused` (newline, invalid UTF-8), `test_a_symlink_in_results_is_refused_and_not_read`, `test_encoded_traversal_never_leaves_results`, the Playwright test above |

Local Qodo review (base `origin/t/48-reliability`, ticket #48): loop 1 clean, 0 findings.

Local: 607 pytest tests pass (4 skipped), 20 Playwright tests pass, ruff, mypy and verify 8/8 clean.
