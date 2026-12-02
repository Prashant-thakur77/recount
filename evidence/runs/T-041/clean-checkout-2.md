# README setup walkthrough from a clean checkout

- **Who ran it:** a fresh agent session told only to clone the branch and follow the README's "Prerequisites" and "Run it" sections. No prior knowledge of the project; only README.md (and the Makefile it drives) was read.
- **Branch / commit:** `t/72-readme-setup-gaps` at `38f9d42ac25542a624719612b6556b2bb0cb461e` ("Add prerequisites, a browsers target, a serve port and a tested example request to the setup guide")
- **Date and time:** 2026-12-02, 17:01:16 to 17:03:59 +05:30
- **Machine:** Linux x86_64 (Ubuntu kernel 7.0.0-44)
- **Working copy:** `<scratch>/clean2/recount`; logs in `<scratch>/clean2/logs/`
- **Shell note:** every command ran with `unset VIRTUAL_ENV` first (the machine has an unrelated Python env set globally). This is a machine quirk; it is not counted as a README gap.

## Tool versions

| Tool | Version | README needs |
|---|---|---|
| python3 (on PATH) | 3.10.13 | 3.12+ (uv fetches one if PATH is older) |
| uv | 0.10.9 | uv |
| node | v24.10.0 | 20+ |
| npm | 11.6.1 | npm |
| git | 2.53.0 | git with release tags |
| make | GNU Make 4.4.1 | make |
| bash | 5.3.9 | POSIX shell |

## Steps

### 0. Clone

- Command: `git clone --branch t/72-readme-setup-gaps https://github.com/Prashant-thakur77/recount.git recount`
- Exit code: 0
- Key output: `git tag` lists `engine-v0.0.1`, `engine-v0.1.0`, `engine-v0.2.0`, `engine-v0.3.0`.
- Matches README: yes. The README says a normal clone fetches the release tags, and it did.

### 1. Prerequisite checks

- Commands: `python3 --version`, `uv --version`, `node --version`, `npm --version`, `git --version`, `make --version`
- Exit code: 0 for each
- Result: Node 24 is at least 20. PATH Python is 3.10, older than 3.12, so this run tests the README's claim that uv supplies a suitable Python.
- Matches README: yes. Prerequisites are met as the README defines them.

### 2. `make setup`

- Exit code: 0
- Duration: 17.0 s
- Key output:
  - `uv sync --frozen` / `Using CPython 3.13.12` / `Creating virtual environment at: .venv` / 47 packages installed
  - `cd reference && npm ci`: `added 106 packages ... 3 vulnerabilities (1 moderate, 2 critical)`
  - `cd web && npm ci`: `added 124 packages ... found 0 vulnerabilities`
  - uv warning: `Failed to hardlink files; falling back to full copy` (the cache and checkout are on different filesystems; harmless)
- Matches README: yes. uv picked CPython 3.13.12 even though PATH has 3.10. Limit: that Python was already in uv's managed-Python store on this machine (`~/.local/share/uv/python/cpython-3.13-...`), so this run did not test the "uv downloads a suitable Python" path.

### 3. `make test`

- Exit code: 0
- Duration: 29.6 s
- Key output:
  - pytest: `660 passed, 4 skipped, 1 warning in 27.56s` (the warning is Starlette's deprecation notice about `httpx` in `starlette.testclient`)
  - reference: `Test Files  5 passed (5)` / `Tests  41 passed (41)` (after `npx tsc --noEmit`)
- Skipped tests (`pytest -rs`):
  - `tests/evals/test_e1_mapping.py:193: QC FY2024 data not downloaded (make qc-download); CI's qc-fidelity job runs it`
  - `tests/lookback/test_lookback.py:77: needs make qc-download`
  - `tests/lookback/test_lookback.py:316: needs the QC data and the git tags`
  - `tests/qc/test_qc_data.py:69: the full file is checked after make qc-download`
- Matches README: yes. The README says "The tests that read the USDA QC FY2024 file (4 today) are skipped until it is present; `make qc-download` fetches it". Exactly 4 were skipped, all for the QC file. `make qc-download` was not run, as instructed.

### 4. `make verify`

- Exit code: 0
- Duration: 0.4 s
- Key output: 8 invariants each `ok` (no-attribution, constructed-label, agent-rules, registry, no-float-money, params-sources, registry-ids, no-adverse-tools), then `8/8 invariants passed`
- Matches README: yes ("repository invariants").

### 5. `make compare`

- Exit code: 0
- Duration: 1.5 s
- Key output: `"seed": 20270`, `"corpus_count": 10000`, `"golden_count": 21`, `"boundary_count": 120`, `"verified_variant_count": 425`, `"compared": 10566`, `"agree": 10566`, `"disagree": 0`
- Matches README: yes ("engine vs reference on golden + 10,000 seeded households"). The total also includes boundary households and verified variants.

### 6. `make browsers`

- Exit code: 0
- Duration: 0.5 s
- Key output: `cd web && npx playwright install chromium` with no further output. Playwright in `web/` is 1.65.2.
- Matches README: yes, the command is as documented. Limit: `~/.cache/ms-playwright` already held `chromium-1255` and `chromium_headless_shell-1255`, so nothing was downloaded. This run did not test a cold download, or the `--with-deps` system-library note for fresh Linux machines.

### 7. `make e2e`

- Exit code: 0
- Duration: 6.8 s (includes the `web` build: `tsc --noEmit && vite build`)
- Key output: `Running 20 tests using 3 workers` ... `20 passed (4.2s)`. This includes `CBPP household: $673.00 with a cited shelter line`.
- Matches README: yes ("browser tests against the real API").

### 8. `make serve PORT=8011` (background)

- Command: `nohup make serve PORT=8011 > ../logs/serve.log 2>&1 &`, then a poll of `http://127.0.0.1:8011/docs` until it answered
- Port 8011 was free beforehand.
- Ready after: 2.0 s (UI rebuilt first: `✓ built in 491ms`)
- Key output:
  - `uv run --frozen uvicorn api.main:app --reload --port "$PORT"`
  - `Uvicorn running on http://127.0.0.1:8011 (Press CTRL+C to quit)`
  - `Started reloader process [...] using WatchFiles`
  - `Application startup complete.`
  - `GET /` returned 200 and `GET /docs` returned 200
- Matches README: yes. The UI is rebuilt first, the server runs with `--reload`, and `PORT=` changes the port.

### 9. README curl example (port changed to 8011)

- Command:
  ```bash
  curl -s -X POST http://127.0.0.1:8011/api/calc -H 'Content-Type: application/json' \
    -d @docs/examples/calc-request.json
  ```
- Exit code: 0
- Duration: 0.05 s
- Key output: `status` `ELIGIBLE`, `allotment_cents` `67300`, `inconclusive_reasons` `[]`, `ineligible_reasons` `[]`. The 13 entries in `lines` all have a `rule` that starts with `7 CFR 273` (for example `7 CFR 273.8(b)`, `7 CFR 273.9(d)(6)(ii)`, `7 CFR 273.10(e)(2)(ii)(A)`), and each carries a verbatim `excerpt`.
- The request body matches the `data/golden/households.yaml` household with `expected: status: ELIGIBLE, allotment_cents: 67300`.
- Matches README: yes ("ELIGIBLE with `allotment_cents` 67300 ($673) and an explanation in which every line cites 7 CFR 273"). The explanation is in a JSON field named `lines`, not `explanation` (see Gaps, minor).

### 10. Stop the server by PID

- Process tree: `make(345482)---uv(345778)---python(345781) [uvicorn reloader]---python(345783) [server]`
- Command: `kill -TERM 345781` (the uvicorn reloader PID; `pkill -f` was not used)
- Result: the log shows `Shutting down` ... `Finished server process [345783]` / `Stopping reloader process [345781]`. All five PIDs, including make and uv, exited, and port 8011 was no longer listening.
- Matches README: the README says nothing about stopping the server. uvicorn's own banner says `Press CTRL+C to quit`.

### 11. `make serve PORT=abc`

- Exit code: 2
- Duration: 1.7 s
- Key output: the web UI is built first (`cd web && npm run build` ... `✓ built in 538ms`), then `PORT must be a number, got 'abc'` and `make: *** [Makefile:67: serve] Error 2`. No server started; nothing was listening on 8000.
- Matches README: the README does not describe invalid ports. The behaviour is a clear error with a non-zero exit. The port is only checked after the UI build has run.

### Afterwards

- `git status --short` in the clone: empty (no tracked file changed; `.venv`, `node_modules` and `web/dist` are ignored).
- Nothing was committed, pushed or posted. No paid API key was used.

## Gaps

No blocking gaps: every README step worked as written and gave the documented result. Smaller points:

1. **Response field name (minor wording).** The README says the answer has "an explanation in which every line cites 7 CFR 273". The JSON has no `explanation` key; the lines are under `lines`, with the citation in each line's `rule`. Evidence: the top-level keys are `fiscal_year, unit_size, area, status, allotment_cents, lines, inconclusive_reasons, ineligible_reasons, options, if_costs_verified_allotment_cents`. A reader who searches the output for `explanation` will not find it.
2. **Stopping `make serve` is not described (minor).** The README tells the reader to run `make serve` and then curl in the same session, but does not say that `make serve` stays in the foreground, that the curl needs a second terminal, or how to stop it (Ctrl+C, per uvicorn's banner). Running it in the background, as here, leaves a make → uv → uvicorn reloader → worker tree. Stopping the reloader PID shut the whole tree down cleanly.
3. **`make serve PORT=abc` builds the UI before rejecting the port (not a README gap).** The port check runs after the `web` prerequisite, so a typo costs a full UI build (about 1.7 s here) before the error `PORT must be a number, got 'abc'` (exit 2).
4. **`npm ci` in `reference/` reports 3 vulnerabilities, 2 of them critical (not a README gap).** `npm audit` lists `tinypool <=2.1.1` (critical, prototype pollution to RCE) and `@vitest/mocker <=4.1.11` (moderate), both pulled in through the dev dependency `vitest`. The fix is `vitest@5.1.2`, a breaking change. The README does not mention this, so a newcomer sees "2 critical" on first setup with no context.

Not tested on this machine, so neither confirmed nor refuted:

- uv downloading Python 3.12+ (CPython 3.13.12 was already in uv's store).
- A cold Chromium download and the `--with-deps` system-library advice (Chromium 1255 was already cached).
- The four QC-dependent tests (`make qc-download` was not run, by instruction).
