# T-030 local Qodo review (quality gate)

Ticket: https://github.com/Prashant-thakur77/recount/issues/53
Command: `qodo review --base origin/t/25-reference-shelter-rounding --ticket <issue> --extended --context-file <decisions>` (Qodo CLI 2.9.1). Loops 1 and 2 left `evals/e6/answers.jsonl` (312 KB of answer text) out of the pathspec for size; loop 3 included it.

## Order of events (the evidence that the prompt came first)

1. `c65a41f` "Declare the E6 prompt, sample and targets and add the E6 runner before the first run": committed 2026-12-02 04:00:03 +05:30 (2026-12-01 22:30:03 UTC) and pushed before any model call. It holds `evals/e6/prompt.md` (SHA-256 `80a193923388d14e3ef7440e9e99009eb0b087a526c37b6b694dde82db4a5e44`), `evals/e6/sample.json` and the E6 section of `evals/TARGETS.md`.
2. The run started at 2026-12-01T22:30:14Z and finished at 2026-12-01T22:39:32Z (`evals/e6/run.json`). Every one of the 200 answer records has `attempts` 1 and no problems.
3. `690cca8` adds the answers and `evals/results/e6.json`. No later commit changes the prompt or the sample.

Before the prompt commit the CLI was checked only with an unrelated one-word prompt, and the runner was exercised with a fake CLI script whose outputs were deleted before the commit.

## Loops

| Loop | Result |
|---|---|
| 1 | 3 new (2 action required, 1 remediation recommended) |
| 2 | 1 new (informational), 1 still open, 2 resolved |
| 3 | 0 new, 1 still open, 1 resolved |

| Finding | Outcome |
|---|---|
| A second model's calls appear on every unit (`output_tokens_by_model` lists `claude-haiku-5-5`) | Fixed. A `--debug-file` log of a one-word test call shows the CLI dispatching a side request to that model at the same moment as the answer request. Each answer now records `answer_model`: the one model whose output tokens equal the answer turn's `usage.output_tokens`. `response_problems()` rejects an answer turn from any other model, and scoring refuses answers not written by `model_id`. All 200 cached raw responses (SHA-256 checked against `answers.jsonl`) give `claude-opus-5-5`; the field was backfilled from them and no other field changed (checked record by record). `e6.json` now has `answers_by_model` and a note. Tests: `test_the_answer_model_is_the_one_that_wrote_the_answer_turn`, `test_answers_from_another_model_are_refused_when_scoring`. |
| Reruns mislabel old answers as a new model | Fixed. `refuse_another_model()` stops a resumed run whose answers or `run.json` come from another model. Test: `test_a_resumed_run_cannot_mix_models`. |
| Switching models after an empty run gives a blank list (informational) | Fixed: the two cases give separate messages naming `answers.jsonl` or `run.json`. |
| Readers cannot reproduce E6: `answers.jsonl` is absent | Answered, not changed. The file is committed (`git ls-files evals/e6` lists it); loops 1 and 2 left it out for size. Loop 3 included it and the finding was carried over unchanged as "still open". Checked by hand: with the raw response cache moved away, `make e6` rewrote `evals/results/e6.json` with no diff from the committed file. Left for the PR review to judge. |

Two loops passed without progress on the last finding, so the local loop stopped there and the PR review is the arbiter.

## Gate

`ruff check`, `ruff format --check`, `mypy`, `pytest` (454 passed) and `python -m tools.verify` (4/4) pass.

Low findings for the maintainer: none reported.
