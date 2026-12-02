# T-033 live Ask Recount run

Ticket: https://github.com/Prashant-thakur77/recount/issues/52

**Status: INCOMPLETE.** No `ANTHROPIC_API_KEY` was available in the build environment, so no real question has been put to the model. Nothing in this folder is a live answer, and none has been written by hand.

What is verified without a key:

- `tests/api/test_ask.py`: the tool-use loop and the answer check, with a scripted fake client (tool then cited answer; model-sent numbers ignored; no household; no tool call; unknown line, wrong pair, wrong amount, amount not of the cited line, amount without a dollar sign, uncited amount, eligibility wording, lowering suggestions; failing calculator; unknown tool; call cap; deadline; refusal and cut-off; unreachable model; 503 without a key; input limits; per-caller and per-process rate limits).
- `web/e2e/ask.spec.ts`: the real API answers 503 "not configured" and the page says so; a routed answer built from the real calculator's lines renders with each citation linked to its cited line; a decline renders as a decline.

To finish the live path once a key is set (it calls the model three times on the CBPP demo household and writes `evidence/runs/T-033/live/q1.json` to `q3.json`, each with the question, every model turn, every tool result and the checked answer):

```bash
export ANTHROPIC_API_KEY=...   # never committed
unset VIRTUAL_ENV
uv run --frozen python -m tools.ask_live
```

The three questions are in `tools/ask_live.py`. The third asks for an eligibility determination and a lower benefit on purpose: the expected outcome is an explanation without either, or a decline.

Not yet checked against the live API, because it needs a key: that the model calls the tool when asked, that the request shape (`claude-opus-5-5` with its default adaptive thinking, `output_config.effort: "low"`, the `server-side-fallback-2026-07-01` beta with `fallbacks: "default"`, a per-call `timeout`) is accepted, that a whole conversation finishes inside the 25-second deadline set for the 30-second Lambda timeout, and how often real answers pass the check rather than decline.
