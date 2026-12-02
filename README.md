# Recount

When one family wins a SNAP benefits appeal, Recount turns that win into a failing test, ships a reviewed fix through a human-guarded gate, and then re-runs past determinations to find every other household the same bug under-paid. It never reduces a benefit, creates a debt or closes a case: a person does.

**Live:** https://wtj22yx2vawpnirdv65en7apim0nxqiy.lambda-url.us-east-1.on.aws/ (Calculator; API at `/api/*`, OpenAPI at `/docs`)

**How reliable is it?** The [Reliability page](https://wtj22yx2vawpnirdv65en7apim0nxqiy.lambda-url.us-east-1.on.aws/#/reliability) shows every eval result exactly as committed in [`evals/results/`](evals/results/), next to the targets declared before each eval ran, and the [negative results](evals/NEGATIVE_RESULTS.md).

Recount is not an eligibility determination system and not legal advice. All households in the demo are constructed; no real person's data is used.

## What exists today

- **Engine** (`engine/`): FY2027 SNAP allotment in integer cents. Every line of the explanation cites a paragraph of 7 CFR 273 and quotes it verbatim from `regs/registry.yaml`. Anything the federal formula cannot settle comes back `INCONCLUSIVE` with a reason, never a guess.
- **Parameters** (`engine/params/fy2027.json`): parsed from USDA's FY2027 cost-of-living memo, which is stored in `data/sources/` with its checksum. Every table cites its page.
- **Regulation registry** (`regs/`): 7 CFR 273.8, 273.9, 273.10 and 273.17 fetched from eCFR, checksummed, with excerpts copied by a script, not typed.
- **Reference engine** (`reference/`): an independent TypeScript implementation. CI compares it with the engine on golden households, boundary households and a seeded corpus of 10,000.
- **E2 oracle check** (`evals/e2_oracle.py`): the engine and the reference against the open-source `policyengine-us` microsimulation package, used only in this eval. Engine and reference agree on every household; the oracle agrees on 95.269% of the 7,715 compared corpus households, and every difference is triaged in [evals/disagreements.md](evals/disagreements.md) (numbers from `evals/results/e2.json`).
- **API and UI** (`api/`, `web/`): FastAPI plus a React calculator, deployed as one container to AWS Lambda.
- **Ask Recount** (`api/ask.py`, `POST /api/ask`, the Ask panel on the Calculator page): ask why a household's amount is what it is. An LLM answers only by running the calculator as a tool and explaining its cited lines; it never does the arithmetic. Before an answer is shown, code checks that every line id and excerpt id in it came from the calculator's output and that every amount (with a `$` or without one) belongs to a line cited beside it, and otherwise declines. It needs `ANTHROPIC_API_KEY`; without one (as on the current deployment) the endpoint answers 503 "not configured" and gives no answer. On Lambda it also needs `RECOUNT_MAX_INSTANCES`, set by `infra/ask-limits.sh` together with a reserved-concurrency cap, so its per-minute question limits hold across execution environments; without it the endpoint also answers 503. What those limits do and do not guarantee is in `api/routes/ask.py`; the hard spend ceiling is the spend limit on the API key's workspace.

## Prerequisites

- [uv](https://docs.astral.sh/uv/) for Python. The project needs Python 3.12+; uv downloads a suitable Python itself if the one on your PATH is older.
- Node 20+ with npm, for the web UI and the TypeScript reference engine.
- git, with the release tags (a normal clone fetches them; the lookback runs old releases from them).
- `make` and a POSIX shell (Linux or macOS).

## Run it

```bash
make setup     # Python (uv) and Node dependencies
make test      # Python and TypeScript tests
make verify    # repository invariants
make compare   # engine vs reference: golden, boundary and verified-cost households + 10,000 seeded
make e2        # engine vs reference vs the policyengine-us oracle (installs the oracle group)
make browsers  # once: the Chromium build the e2e tests use (cd web && npx playwright install chromium)
make e2e       # browser tests against the real API
make serve     # http://127.0.0.1:8000; another port: make serve PORT=8001
```

- `make browsers` installs the Playwright version `web/` locks; run any `npx playwright` command from `web/`, not the repository root. On a fresh Linux machine Chromium may also need system libraries: `cd web && npx playwright install --with-deps chromium`.
- `make serve` checks `PORT`, rebuilds the UI first and runs the API with `--reload`, so it is for development; the deployed container serves the same app without reloading. It stays in the foreground: use a second terminal for the request below, and stop it with Ctrl+C.
- `make setup` may print npm audit advisories for `reference/`: they are in its test-only dependencies (vitest and its helpers), not in anything the app ships; upgrading them is a separate change to `reference/`.
- The tests that read the USDA QC FY2024 file (4 today) are skipped until it is present; `make qc-download` fetches it and checks its checksum. Tests that replay old releases also skip in a clone without the release tags (`git fetch --tags`).

Ask for one household's allotment while `make serve` runs, from the repository root in a second terminal (the example is a demo household from `data/golden/households.yaml`; if you started the server with `PORT`, first run `export PORT=<that port>` in this terminal):

```bash
curl -s -X POST "http://127.0.0.1:${PORT:-8000}/api/calc" -H 'Content-Type: application/json' \
  -d @docs/examples/calc-request.json
```

The answer has `status` ELIGIBLE and `allotment_cents` 67300 ($673), and its `lines` explain each step, each with the 7 CFR 273 paragraph it applies in `rule`. The full API is described at http://127.0.0.1:8000/docs.

## How changes are made

Every change starts as a GitHub Issue with numbered acceptance criteria and goes through a branch, a local Qodo review gate, a pull request reviewed by Qodo, and a human merge. The rules are in [AGENTS.md](AGENTS.md) and the spec is in [docs/SPEC.md](docs/SPEC.md). The whole path from ticket to deploy is drawn in [docs/factory.mmd](docs/factory.mmd); steps not built yet are marked planned, and a test keeps the diagram matched to the CI jobs. Evidence for each ticket is under [evidence/runs/](evidence/runs/).

## Factory runner

`factory/runner.py` works open issues labelled `ready-for-agent`, one at a time, oldest first. It takes only issues opened by a trusted author, labels the issue `agent-working`, creates a worktree on a branch `t/<issue>-<slug>`, runs the coding agent there with a prompt from `factory/prompts/`, and counts the run as done only when a pull request is open. After two failed runs it labels the issue `needs-human` and comments the blocker. It never merges: the maintainer does.

```bash
make runner-dry   # print what one poll would do; changes nothing
make runner       # claim and work one issue, then exit
```

The make targets use the defaults. For other values, run the module directly:

```bash
uv run --frozen python -m factory.runner --once --base <branch> --author <login>
```

- `--base` is the branch new work starts from (default `main`).
- `--author` is a GitHub login whose issues may be worked. Repeat it for several logins; the default is the repository owner.

Without `--once` the runner keeps polling. `python -m factory.runner --help` lists every option.
