# README setup check: clean clone of `t/72-readme-setup-gaps`

- **Who ran it:** a fresh agent session told only to clone the branch and follow the README's "Prerequisites" and "Run it" sections. No prior knowledge of the project.
- **Where:** `<scratch>/clean3/recount` (new folder; nothing else on the machine touched).
- **Clone:** `git clone --branch t/72-readme-setup-gaps https://github.com/Prashant-thakur77/recount.git recount` (exit 0)
- **Commit:** `17e1f37a6224b1de5c5361a33c782dda568695f0`
- **Date/time:** 2026-12-02, started 11:42:55 UTC
- **Shell note:** `unset VIRTUAL_ENV` before every command (an unrelated Python env is set globally on this machine).
- **Logs:** `<scratch>/clean3/logs/*.log`, response body `<scratch>/clean3/logs/calc.json`.

## Prerequisites (README "Prerequisites")

| Tool | README asks | Found | OK |
|---|---|---|---|
| uv | installed | uv 0.10.9 | yes |
| Python | 3.12+ (uv fetches one if PATH is older) | PATH `python3` = 3.10.13; uv picked CPython 3.13.12 for `.venv` | yes |
| Node | 20+ with npm | v24.10.0, npm 11.6.1 | yes |
| git with release tags | normal clone fetches them | git 2.53.0; 4 tags: engine-v0.0.1, engine-v0.1.0, engine-v0.2.0, engine-v0.3.0 | yes |
| make + POSIX shell | Linux or macOS | GNU Make 4.4.1, bash 5.3.9, Linux x86_64 | yes |

Caveat: this machine already had a uv-managed CPython 3.13.12 and Playwright Chromium builds in the user caches, so the "uv downloads a Python" and "Chromium download" paths were not exercised from zero.

## Run it (README "Run it"), in order

### 1. `make setup`
- Exit **0**, 2.3 s.
- Key output: `uv sync --frozen` -> `Using CPython 3.13.12`, `Creating virtual environment at: .venv`, `Installed 47 packages`; `cd reference && npm ci` -> `added 106 packages`, `3 vulnerabilities (1 moderate, 2 critical)`; `cd web && npm ci` -> `added 124 packages`, `found 0 vulnerabilities`.
- Matches README ("Python (uv) and Node dependencies"): **yes**.
- Observation: `npm audit` in `reference/` names `tinypool <=2.1.1` (critical) and `@vitest/mocker <=4.1.11` (moderate), both test tooling. Not a README step failure.

### 2. `make test`
- Exit **0**, 27.1 s.
- Key output: pytest `660 passed, 4 skipped, 1 warning in 25.15s`; reference `npx tsc --noEmit && npx vitest run` -> `Test Files 5 passed (5)`, `Tests 41 passed (41)`.
- Skip reasons (`pytest -rs`): all four need the QC FY2024 file (`make qc-download`), one also the git tags.
- Matches README ("Python and TypeScript tests"; "4 today" skipped until the QC file is present): **yes**.
- Warning: `StarletteDeprecationWarning: Using httpx with starlette.testclient is deprecated`.

### 3. `make verify`
- Exit **0**, 0.34 s.
- Key output: 8 invariants each `ok` (no-attribution, constructed-label, agent-rules, registry, no-float-money, params-sources, registry-ids, no-adverse-tools), `8/8 invariants passed`.
- Matches README ("repository invariants"): **yes**.

### 4. `make compare`
- Exit **0**, 1.3 s.
- Key output: `"seed": 20270`, `"corpus_count": 10000`, `"golden_count": 21`, `"boundary_count": 120`, `"verified_variant_count": 425`, `"compared": 10566`, `"agree": 10566`, `"disagree": 0`.
- Matches README ("engine vs reference on golden + 10,000 seeded households"): **yes** (it also compares 120 boundary and 425 verified-variant households, which the README's line does not mention).

### 5. `make browsers`
- Exit **0**, 0.49 s.
- Command run by make: `cd web && npx playwright install chromium`; no further output (Chromium already in `~/.cache/ms-playwright`). `cd web && npx playwright --version` -> `Version 1.65.2`.
- Matches README: **yes**, but the download itself was not exercised (cached). `--with-deps` was not needed and not run.

### 6. `make e2e`
- Exit **0**, 6.7 s.
- Key output: builds the UI first (`tsc --noEmit && vite build`, `built in 540ms`), Playwright starts the API (`Uvicorn running on http://127.0.0.1:8123`), `Running 20 tests using 3 workers`, `20 passed (4.3s)`.
- Matches README ("browser tests against the real API"): **yes**.

### 7. `make serve PORT=8012` (background)
- Started with `nohup make serve PORT=8012 > logs/serve.log 2>&1 &`; make PID 387144.
- Ready (GET `/docs` -> 200) after 2.6 s.
- Key output: `cd web && npm run build` (UI rebuilt first), then `uv run --frozen uvicorn api.main:app --reload --port "$PORT"`, `Uvicorn running on http://127.0.0.1:8012`, `Started reloader process ... using WatchFiles`, `Application startup complete.`
- Matches README ("checks PORT, rebuilds the UI first and runs the API with --reload"; "another port: make serve PORT=8001"): **yes**.

### 8. README curl example (port changed from 8000 to 8012 only)
```bash
curl -s -X POST http://127.0.0.1:8012/api/calc -H 'Content-Type: application/json' \
  -d @docs/examples/calc-request.json
```
- Run from the repository root. Exit **0**, 0.06 s.
- Field-by-field against the README's description:

| README says | Response | Match |
|---|---|---|
| `status` ELIGIBLE | `"status": "ELIGIBLE"` | yes |
| `allotment_cents` 67300 ($673) | `"allotment_cents": 67300` | yes |
| `lines` explain each step | 13 lines: asset test, gross income, gross test, earned deduction, standard deduction, dependent care, adjusted income, shelter costs, excess shelter deduction, net income, net test, max allotment, 30% of net income | yes |
| each line has the 7 CFR 273 paragraph in `rule` | all 13 lines have a `rule` starting `7 CFR 273.` (e.g. `7 CFR 273.9(d)(6)(ii)`); none missing | yes |
| the example is a demo household from `data/golden/households.yaml` | request body (size 3, earned 177900, dependent care 5200, shelter 128300, assets 0) appears there with `expected: status ELIGIBLE, allotment_cents 67300` | yes |
| full API at `/docs` | GET `http://127.0.0.1:8012/docs` -> 200 | yes |

### 9. Stop the server by PID
- Command: `kill -INT -- -387144` (SIGINT to the process group whose leader is make PID 387144, the same signal Ctrl+C sends; no `pkill -f`).
- Exit **0**. Log: `Shutting down`, `Application shutdown complete.`, `Finished server process [387276]`, `Stopping reloader process [387274]`. No process left in the group; port 8012 free afterwards.
- Matches README ("stop it with Ctrl+C"): **yes**.

### 10. `make serve PORT=abc`
- Exit **2**, 0.008 s.
- Output: `PORT must be a number, got 'abc'` then `make: *** [Makefile:67: port-check] Error 2`.
- Refused **before any build**: no `npm run build` line in the output, and `web/dist/index.html` mtime unchanged.
- Matches README ("make serve checks PORT"): **yes**.

### After all steps
- `git status --porcelain` printed nothing: no tracked file changed.
- `make qc-download` was **not** run, as instructed.

## Gaps

No step failed and every README claim checked held. Minor points a newcomer might trip on:

1. **The curl example assumes the repository root as working directory.** `-d @docs/examples/calc-request.json` is a relative path, and the README tells the reader to use "a second terminal", which may open elsewhere. A `cd` into the clone (or a note) would avoid a confusing curl error.
2. **`make compare`'s one-liner undercounts what it does.** The output compares 10,566 households (21 golden + 120 boundary + 425 verified variants + 10,000 seeded); the README line says "golden + 10,000 seeded". Not wrong, just incomplete (the "What exists today" section does mention boundary households).
3. **`make setup` reports 3 npm vulnerabilities (2 critical) in `reference/`** (`tinypool`, `@vitest/mocker`, test tooling). The README does not mention it, so a newcomer may wonder whether setup went wrong.

Not exercised on this machine (cached already, so not verified from zero): uv downloading a Python when PATH has an older one, Playwright downloading Chromium, and `npx playwright install --with-deps chromium`.
