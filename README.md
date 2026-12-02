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
- **API and UI** (`api/`, `web/`): FastAPI plus a React calculator, deployed as one container to AWS Lambda.
- **Ask Recount** (`api/ask.py`, `POST /api/ask`, the Ask panel on the Calculator page): ask why a household's amount is what it is. An LLM answers only by running the calculator as a tool and explaining its cited lines; it never does the arithmetic. Before an answer is shown, code checks that every line id and excerpt id in it came from the calculator's output and that every amount (with a `$` or without one) belongs to a line cited beside it, and otherwise declines. It needs `ANTHROPIC_API_KEY`; without one (as on the current deployment) the endpoint answers 503 "not configured" and gives no answer. On Lambda it also needs `RECOUNT_MAX_INSTANCES`, set by `infra/ask-limits.sh` together with a reserved-concurrency cap, so its per-minute question limits hold across execution environments; without it the endpoint also answers 503. What those limits do and do not guarantee is in `api/routes/ask.py`; the hard spend ceiling is the spend limit on the API key's workspace.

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

Every change starts as a GitHub Issue with numbered acceptance criteria and goes through a branch, a local Qodo review gate, a pull request reviewed by Qodo, and a human merge. The rules are in [AGENTS.md](AGENTS.md) and the spec is in [docs/SPEC.md](docs/SPEC.md). Evidence for each ticket is under [evidence/runs/](evidence/runs/).
