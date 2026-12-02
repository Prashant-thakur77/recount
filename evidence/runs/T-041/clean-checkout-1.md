# Clean-checkout README walkthrough: Recount

Who ran it: a fresh agent session with no earlier context of this project, told only to clone the branch and follow the README. Nothing in the clone was edited; `git status` was empty afterwards.

- Repo: https://github.com/Prashant-thakur77/recount.git, branch `t/67-final-appeal-a022`
- Commit: `a3a370fba16dd0cc2bcdcb51182d1de5fe2bec1e`
- Date: 2026-12-02, 16:41 to 16:44 IST (+05:30)
- Folder: `<scratch>/clean/recount`
- Every command ran with `unset VIRTUAL_ENV` first.
- Full logs for each step: `<scratch>/logs/*.log`

## Tool versions

| Tool | Version |
|---|---|
| python3 on PATH | 3.10.13 (pyenv) |
| Python used by uv for the venv | CPython 3.13.12 (already in uv's managed store; `pyproject.toml` requires `>=3.12`) |
| uv | 0.10.9 |
| node | v24.10.0 |
| npm | 11.6.1 |
| git | 2.53.0 |
| Playwright (web/) | 1.65.2 |

## Steps

### 0. Clone

```
git clone --branch t/67-final-appeal-a022 https://github.com/Prashant-thakur77/recount.git recount
```
Exit 0, 5.7 s. Tags `engine-v0.0.1`, `engine-v0.1.0`, `engine-v0.2.0` and `engine-v0.3.0` came with the clone.

### 1. `make setup`

Exit 0, 2.3 s (the uv and npm caches were warm, so a cold machine will take longer).
```
uv sync --frozen
Using CPython 3.13.12
Creating virtual environment at: .venv
...
Installed 47 packages in 71ms
cd reference && npm ci
added 106 packages, and audited 107 packages in 793ms
3 vulnerabilities (1 moderate, 2 critical)
To address all issues (including breaking changes), run:
  npm audit fix --force
cd web && npm ci
added 124 packages, and audited 125 packages in 702ms
found 0 vulnerabilities
```
Matches the README ("Python (uv) and Node dependencies"). `npm ci` in `reference/` reports 3 audit findings: vitest / @vitest/mocker (moderate) and tinypool (critical). These are dev-only test dependencies.

### 2. `make test`

Exit 0, 29.2 s.
```
646 passed, 4 skipped, 1 warning in 27.28s
cd reference && npx tsc --noEmit && npx vitest run
 ✓ test/fy2024.test.ts (2 tests)
 ✓ test/shelter.test.ts (1 test)
 ✓ test/homeless.test.ts (6 tests)
 ✓ test/money.test.ts (10 tests)
 ✓ test/golden.test.ts (22 tests)
 Test Files  5 passed (5)
      Tests  41 passed (41)
```
Matches the README ("Python and TypeScript tests"). The 4 skips, from `pytest -rs`:
```
tests/evals/test_e1_mapping.py:193: QC FY2024 data not downloaded (make qc-download); CI's qc-fidelity job runs it
tests/lookback/test_lookback.py:77: needs make qc-download
tests/lookback/test_lookback.py:316: needs the QC data and the git tags
tests/qc/test_qc_data.py:69: the full file is checked after make qc-download
```
Warning: `StarletteDeprecationWarning: Using httpx with starlette.testclient is deprecated; install httpx2 instead.`

### 3. `make verify`

Exit 0, 0.3 s.
```
no-attribution       ok
constructed-label    ok
agent-rules          ok
registry             ok
no-float-money       ok
params-sources       ok
registry-ids         ok
no-adverse-tools     ok

8/8 invariants passed
```
Matches the README ("repository invariants").

### 4. `make compare`

Exit 0, 1.3 s.
```
uv run --frozen python -m tools.compare_engines --seed 20270 --count 10000
  "corpus_count": 10000,
  "boundary_count": 120,
  "corpus_sha256": "3892d11b4134d794f064647cab44f6371da77f7b581065855749c789da242669",
  "golden_count": 21,
  "verified_variant_count": 425,
  "compared": 10566,
  "agree": 10566,
  "disagree": 0,
  "engine_status_counts": { "ELIGIBLE": 5868, "INCONCLUSIVE": 2405, "INELIGIBLE": 1847 }
```
Matches the README ("engine vs reference on golden + 10,000 seeded households"): 0 disagreements.

### 5. `npx playwright install chromium` (the README's e2e prerequisite)

The README does not say which directory to run it from.
- From the repo root (no `package.json` there): `npx --no-install playwright install chromium`. Exit 1, 0.6 s:
  `npm error npx canceled due to missing packages and no YES option: ["playwright@1.65.2"]`. Run interactively, npx would ask to download a standalone `playwright` package instead.
- From `web/`: `cd web && npx playwright install chromium`. Exit 0, 0.4 s, no output. Chromium builds 1243 and 1255 were already in `~/.cache/ms-playwright`, so this machine did not test a real download.

### 6. `make e2e`

Exit 0, 6.4 s. It builds `web/` first, then Playwright starts its own server on port 8123.
```
Running 20 tests using 3 workers
  ✓ [chromium] › e2e/calculator.spec.ts:3:1 › CBPP household: $673.00 with a cited shelter line
  ✓ [chromium] › e2e/reliability.spec.ts:16:1 › Reliability: every E1 number equals evals/results/e1.json
  ✓ [chromium] › e2e/lookback.spec.ts:13:1 › Who else: the totals equal lookback.json
  ...
  20 passed (4.1s)
```
Matches the README ("browser tests against the real API").

### 7. `make serve` (in the background)

Before starting, port 8000 was free (`ss -ltn` showed no listener). The UI built (vite, 509 ms). Uvicorn reported `Uvicorn running on http://127.0.0.1:8000` with `--reload` and passed `/api/health` about 2.1 s after launch.

- `curl -s http://127.0.0.1:8000/`: HTTP 200, the built `index.html` (`<title>Recount</title>`, `<div id="root">`, hashed `/assets/index-*.js` and `.css`). This matches the README.
- `curl -s http://127.0.0.1:8000/docs`: HTTP 200 (OpenAPI UI).
- `curl -s http://127.0.0.1:8000/api/health`: `{"status":"ok","engine_version":"0.1.0","fiscal_years":[2024,2027],"unusable_fiscal_years":[],"registry_entries":52}`
- Example household: the README has none, so I took the first entry from `GET /api/demo/fixtures` (`cbpp-3person-fy2027`), which I found through `/openapi.json`. I sent its `household` and `options`:
  ```
  curl -s -X POST http://127.0.0.1:8000/api/calc -H 'Content-Type: application/json' -d @cbpp.json
  ```
  body: `{"household": {"fiscal_year": 2027, "area": "contiguous", "unit_size": 3, "elderly_or_disabled_members": 0, "earned_income_cents": 177900, "unearned_income_cents": 0, "dependent_care_cents": 5200, "child_support_paid_cents": 0, "medical_expenses_cents": 0, "shelter_costs_cents": 128300, "homeless_shelter_deduction": false, "assets_cents": 0, "categorically_eligible": null, "program": "regular", "utilities": "actual", "initial_month": false}, "options": {"income_rounding": "whole_dollars", "net_30pct_rounding": "round_30pct_up", "child_support": null}}`

  Exit 0, HTTP 200, 9 ms. Result: `status: ELIGIBLE`, `allotment_cents: 67300` ($673.00, the same figure the e2e test expects), with 13 explanation lines. Each line cites a rule and quotes it, for example `{"id": "SNAP.NET_30PCT", "rule": "7 CFR 273.10(e)(2)(ii)(A)", "excerpt_id": "REG-273.10-e-2-ii-A", ...}`.
- `POST /api/calc` with `{}`: HTTP 422, `{"detail":[{"type":"missing","loc":["body","household"],"msg":"Field required",...}]}`. The input check works.
- Stopped with SIGTERM to make's children and make. The log shows `Shutting down ... Stopping reloader process`. Afterwards a request to port 8000 got no connection (curl HTTP 000) and no `uvicorn api.main:app` process was left.

Matches the README ("http://127.0.0.1:8000").

### After all steps

`git status --short` was empty. No tracked file changed (`web/dist`, `.venv` and `node_modules` are ignored).

## Gaps

1. **Prerequisites are not listed.** The README never names uv, Node or Python, or their versions. The versions are only in the config files: `pyproject.toml` has `requires-python = ">=3.12"`, and `reference/package.json` and `web/package.json` have `"engines": {"node": ">=20"}`. On this machine `python3` is 3.10.13, which is too old. Setup still worked because uv used a 3.13 it had already downloaded. On a machine without uv, `make setup` fails at once (`uv: command not found`), and the README does not say how to install uv.
2. **The README does not say where to run `npx playwright install chromium`.** From the repo root it fails without a prompt answer (`npx canceled due to missing packages ... ["playwright@1.65.2"]`). Run interactively, it would pull a separate, unpinned `playwright` package rather than the one `web/` locks. It works from `web/` (`cd web && npx playwright install chromium`). Playwright may also need OS libraries (`npx playwright install --with-deps chromium`) on a fresh Linux machine. That was not tested here because browsers were already cached.
3. **No documented way to change the port.** The README gives only `make serve  # http://127.0.0.1:8000`. The Makefile target is fixed at `uvicorn api.main:app --reload`, with no `PORT` variable, so a newcomer whose port 8000 is busy has no documented option. Port 8000 was free in this run, so this did not block anything.
4. **No example API request.** The README points to "API at `/api/*`, OpenAPI at `/docs`" but has no `curl` example for `/api/calc`. The request needs a nested `{"household": {...}}` object with about 16 fields in integer cents. A newcomer has to find `GET /api/demo/fixtures` or the OpenAPI schema for themselves.
5. **`make serve` runs in development mode.** It uses `--reload`, which the README does not mention. The README also does not say that `make serve` (and `make e2e`) rebuild the web UI first, which needs the `web/` npm install from `make setup`.
6. **Skipped tests are not explained.** `make test` reports `4 skipped`. They need `make qc-download` (a USDA QC file download), which the README's "Run it" section never mentions, although the Makefile lists it.
7. **Minor items in the output:**
   - `npm ci` in `reference/` reports `3 vulnerabilities (1 moderate, 2 critical)` (vitest, @vitest/mocker, tinypool; dev-only).
   - pytest shows a `StarletteDeprecationWarning` about httpx.
   - `/api/health` reports `engine_version: "0.1.0"` (from `engine/pyproject.toml`), while the clone has tags up to `engine-v0.3.0`. This may be intended, but a newcomer could be confused by it.
8. **Not tested:** a cold machine with empty uv, npm and Playwright caches. The fast setup time (2.3 s) and the no-op browser install reflect warm caches.

## Summary

| Step | Exit | Duration | Matches README |
|---|---|---|---|
| clone | 0 | 5.7 s | yes |
| make setup | 0 | 2.3 s (warm caches) | yes |
| make test | 0 | 29.2 s | yes (646 passed, 4 skipped; 41 TS passed) |
| make verify | 0 | 0.3 s | yes (8/8) |
| make compare | 0 | 1.3 s | yes (10566/10566 agree) |
| npx playwright install chromium (root) | 1 | 0.6 s | no: directory not stated |
| npx playwright install chromium (web/) | 0 | 0.4 s | yes (already cached) |
| make e2e | 0 | 6.4 s | yes (20/20) |
| make serve + GET / + POST /api/calc | 200 / 200 | ready in about 2.1 s | yes ($673.00 ELIGIBLE) |
