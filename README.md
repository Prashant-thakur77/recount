# Recount

When one family wins a SNAP benefits appeal, Recount turns that win into a failing test, ships a reviewed fix through a human-guarded gate, and then re-runs past determinations to find every other household the same bug under-paid. It never reduces a benefit, creates a debt or closes a case: a person does.

**Live:** https://wtj22yx2vawpnirdv65en7apim0nxqiy.lambda-url.us-east-1.on.aws/ (Calculator; API at `/api/*`, OpenAPI at `/docs`)

Recount is not an eligibility determination system and not legal advice. All households in the demo are constructed; no real person's data is used.

## What exists today

- **Engine** (`engine/`): FY2027 SNAP allotment in integer cents. Every line of the explanation cites a paragraph of 7 CFR 273 and quotes it verbatim from `regs/registry.yaml`. Anything the federal formula cannot settle comes back `INCONCLUSIVE` with a reason, never a guess.
- **Parameters** (`engine/params/fy2027.json`): parsed from USDA's FY2027 cost-of-living memo, which is stored in `data/sources/` with its checksum. Every table cites its page.
- **Regulation registry** (`regs/`): 7 CFR 273.8, 273.9, 273.10 and 273.17 fetched from eCFR, checksummed, with excerpts copied by a script, not typed.
- **Reference engine** (`reference/`): an independent TypeScript implementation. CI compares it with the engine on golden households, boundary households and a seeded corpus of 10,000.
- **E2 oracle check** (`evals/e2_oracle.py`): the engine and the reference against the open-source `policyengine-us` microsimulation package, used only in this eval. Engine and reference agree on every household; the oracle agrees on 95.269% of the 7,715 compared corpus households, and every difference is triaged in [evals/disagreements.md](evals/disagreements.md) (numbers from `evals/results/e2.json`).
- **API and UI** (`api/`, `web/`): FastAPI plus a React calculator, deployed as one container to AWS Lambda.

## Run it

```bash
make setup     # Python (uv) and Node dependencies
make test      # Python and TypeScript tests
make verify    # repository invariants
make compare   # engine vs reference on golden + 10,000 seeded households
make e2        # engine vs reference vs the policyengine-us oracle (installs the oracle group)
make e2e       # browser tests against the real API (npx playwright install chromium first)
make serve     # http://127.0.0.1:8000
```

## How changes are made

Every change starts as a GitHub Issue with numbered acceptance criteria and goes through a branch, a local Qodo review gate, a pull request reviewed by Qodo, and a human merge. The rules are in [AGENTS.md](AGENTS.md) and the spec is in [docs/SPEC.md](docs/SPEC.md). Evidence for each ticket is under [evidence/runs/](evidence/runs/).
