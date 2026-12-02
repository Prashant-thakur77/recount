# Recount

When one family wins a SNAP benefits appeal, Recount turns that win into a failing test, ships a reviewed fix through a human-guarded gate, and then re-runs past determinations to find every other household the same bug under-paid. It never reduces a benefit, creates a debt or closes a case: a person does.

**Live:** https://wtj22yx2vawpnirdv65en7apim0nxqiy.lambda-url.us-east-1.on.aws/ (Calculator; API at `/api/*`, OpenAPI at `/docs`)

Recount is not an eligibility determination system and not legal advice. All households in the demo are constructed; no real person's data is used.

## What exists today

- **Engine** (`engine/`): FY2027 SNAP allotment in integer cents. Every line of the explanation cites a paragraph of 7 CFR 273 and quotes it verbatim from `regs/registry.yaml`. Anything the federal formula cannot settle comes back `INCONCLUSIVE` with a reason, never a guess.
- **Parameters** (`engine/params/fy2027.json`): parsed from USDA's FY2027 cost-of-living memo, which is stored in `data/sources/` with its checksum. Every table cites its page.
- **Regulation registry** (`regs/`): 7 CFR 273.8, 273.9, 273.10 and 273.17 fetched from eCFR, checksummed, with excerpts copied by a script, not typed.
- **Reference engine** (`reference/`): an independent TypeScript implementation. CI compares it with the engine on golden households, boundary households and a seeded corpus of 10,000.
- **API and UI** (`api/`, `web/`): FastAPI plus a React calculator, deployed as one container to AWS Lambda.

## Run it

```bash
make setup     # Python (uv) and Node dependencies
make test      # Python and TypeScript tests
make verify    # repository invariants
make compare   # engine vs reference on golden + 10,000 seeded households
make e2e       # browser tests against the real API (npx playwright install chromium first)
make serve     # http://127.0.0.1:8000
```

## How changes are made

Every change starts as a GitHub Issue with numbered acceptance criteria and goes through a branch, a local Qodo review gate, a pull request reviewed by Qodo, and a human merge. The rules are in [AGENTS.md](AGENTS.md) and the spec is in [docs/SPEC.md](docs/SPEC.md). The whole path from ticket to deploy is drawn in [docs/factory.mmd](docs/factory.mmd); steps not built yet are marked planned, and a test keeps the diagram matched to the CI jobs. Evidence for each ticket is under [evidence/runs/](evidence/runs/).

## Factory runner

`factory/runner.py` works open issues labelled `ready-for-agent`, one at a time, oldest first. It takes only issues opened by a trusted author whose title starts with a ticket id (for example `T-041 Add the COLA watcher`), and skips issues labelled `agent-working` or `needs-human` or that already have an open pull request (one from a `t/<issue>-` branch, or one that closes the issue). It labels the issue `agent-working`, creates a worktree on a branch `t/<issue>-<slug>`, runs the coding agent there with a prompt from `factory/prompts/`, and counts the run as done only when a pull request is open. After two failed runs it labels the issue `needs-human` and comments the blocker. It never merges: the maintainer does.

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
