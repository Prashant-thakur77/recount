# T-007 local Qodo review (quality gate)

Ticket: https://github.com/Prashant-thakur77/recount/issues/11
Loop 1: no findings (`0 new · 0 still open`). Gate met.

Local checks: `make lint` clean; `make test` all pass, including the 18 golden households through `/api/calc` equal to the engine, 7 invalid-input cases rejected with 422, the OpenAPI document, and the rule-6 test that the only non-GET route is the pure calculation. `make verify` 4/4.

## PR review (Qodo)

| Finding | Outcome |
|---|---|
| Health lists unusable fiscal years (`api/routes/health.py`) | Fixed. `/api/health` now runs probe households (every allotment area, sizes 1 and 20, with deductions and assets) through the engine for each `fy*.json` file. Years the engine cannot load or settle go to `unusable_fiscal_years`, are left out of `fiscal_years`, and the status becomes `degraded`. Failing test first: `test_health_lists_only_fiscal_years_the_engine_can_use` (a file declaring another year, a non-JSON file and a file missing a table). |
