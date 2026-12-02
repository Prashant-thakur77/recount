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

## PR review round on `ad83b43`

| Finding | Outcome |
|---|---|
| User instructions can skew baseline answers | Fixed for future runs. `--safe-mode` already turned off CLAUDE.md files, but settings files still loaded; `cli_command()` now passes `--setting-sources ""`. The committed run used the old command and is not rerun (paid calls); `run_caveats` in `e6.json` and `NEGATIVE_RESULTS.md` say user settings could have applied, and the user settings file on the machine that ran it sets effort `high` for `claude-opus-5-5`. Test: `test_cli_command_loads_no_settings_files`. |
| A changed prompt strands resumed runs | Fixed. `refuse_another_prompt()` stops `run()` before any call when `run.json`'s prompt hash or any recorded message hash differs from the current one. Test: `test_a_resumed_run_cannot_mix_prompts`. |
| Missing answer text can pass as complete | Fixed. `response_problems()` rejects a missing, non-string or blank `result`; `answered()` needs a response hash and answer text, and `run()` and `evaluate()` use it. All 200 committed records have answer text. Tests: `test_a_response_without_answer_text_is_not_an_answer`, `test_a_response_hash_without_answer_text_is_incomplete`. |
| A second model also ran on every E6 unit | Disclosed from the recorded data. Each answer record now has `model_input_tokens`; the 200 committed records were backfilled from the raw responses after checking each SHA-256 against `response_sha256` and that no other field changed. `e6.json` adds `side_requests` (200 `claude-haiku-5-5` side requests, input 263 to 278 tokens larger than the answer request's in every session, so the household facts most likely reached it) and `run_caveats`. `claude-opus-5-5` wrote all 200 scored answers; the headline numbers did not change on re-scoring. Test: `test_side_requests_of_the_cli_are_reported_apart_from_the_answer`. |
| New E6 commands disappear from help (informational) | Fixed: the help pattern accepts digits. Test: `test_make_help_lists_the_e6_targets`. |

Local review, two loops (with and without `answers.jsonl` in the pathspec): nothing new on these changes; the earlier "Readers cannot reproduce E6: `answers.jsonl` is absent" was carried over as still open, though `git ls-files evals/e6` lists the file. Gate: `ruff check`, `ruff format --check`, `mypy`, `pytest` (461 passed) and `make verify` (4/4) pass; the TypeScript reference tests were not run in this worktree (no `node_modules`) and `reference/` is unchanged.

## PR review round on `c6a76f4`

| Finding | Outcome |
|---|---|
| A repeat run erases the settings warning (action required) | Fixed. `run()` returns before touching `run.json` when every unit is answered, and `refuse_another_command()` stops a resume whose recorded command differs from the current one while answers exist, so `run.json`'s command describes every answer and the settings caveat cannot be dropped by a rerun. Tests: `test_a_resumed_run_cannot_mix_commands`, `test_a_run_with_nothing_to_ask_leaves_the_run_record_alone`, `test_a_resume_with_another_command_is_refused_before_any_call`. |
| A second model also ran on every E6 unit (re-raised) | The side request cannot be undone without a rerun, so it stays disclosed rather than hidden. `e6.json` now also computes `calls_per_unit` from the records: `claude-opus-5-5` had one session for each of the 200 units, all 200 sessions also called another model, and `only_model_id_called_once_per_unit` is false. `NEGATIVE_RESULTS.md` quotes these and says the raw responses (not committed) give the side request's token counts only. Test: `test_calls_per_unit_are_counted_from_the_records`. Headline numbers unchanged. |
| Interrupted runs can mix prompt versions (action required) | Fixed. `run()` writes `run.json` (prompt hash, command, model) before the first call, so an interrupted run's answers are tied to their prompt. Test: `test_an_interrupted_run_has_already_recorded_its_prompt_and_command`. |
| The published run cannot use e6-run | Fixed. The command check runs only when there are units to ask, so `make e6-run` on the 200 answered units makes no calls, leaves `run.json` alone and scores. Test: `test_a_run_with_nothing_to_ask_leaves_the_run_record_alone`. |
| Parallel runs can discard paid answers | Fixed. `run()` holds an exclusive `flock` on `evals/e6/.run.lock` (gitignored); a second runner is refused. Test: `test_a_second_runner_is_refused_while_one_holds_the_lock`. |
| An interruption can destroy saved answers | Fixed. `write_answers()` writes a `.partial` file and moves it into place. Test: `test_answers_are_written_whole_or_not_at_all`. |
| Extra records distort a complete report | Fixed. Scoring refuses `answers.jsonl` rows outside the sample. Test: `test_answers_outside_the_sample_are_refused_when_scoring`. |
| Resumed runs undercount model calls | Fixed. A unit asked again keeps the attempts and errors of its failed earlier record (`attempts` summed, `earlier_problems`). The 200 committed records all have `attempts` 1. Test: `test_a_unit_asked_again_keeps_its_earlier_attempts`. |
| A malformed CLI reply aborts the run | Fixed. JSON that is not an object is a failed attempt and is retried. Test: `test_a_json_reply_that_is_not_an_object_is_a_failed_attempt`. |

Re-scoring changed `e6.json` only by adding `calls_per_unit`. Gate: `ruff check`, `ruff format --check`, `mypy`, `pytest` (471 passed) and `make verify` (4/4) pass.
Two local loops this round: the second found nothing new and carried the seven findings over with citations of the code before the fix (the known stale re-attribution), so the PR review is the arbiter.
