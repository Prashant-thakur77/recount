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
