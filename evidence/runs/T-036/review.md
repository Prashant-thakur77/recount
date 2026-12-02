# T-036 local review (Qodo)

Command, each loop: `qodo review --base origin/t/25-reference-shelter-rounding --ticket https://github.com/Prashant-thakur77/recount/issues/49 --extended --context-file <decisions and recent work> -- .` (Qodo CLI 2.9.1). The evidence files were untracked during the loops and were included by the CLI.

## Loop 1 (at 543592c): 4 findings

| Finding | Outcome |
|---|---|
| Correctness/action_required: future parameter files break memo checks (`needs_memo` downloads only years >= the newest file, so once `fy2028.json` exists the FY2027 memo reaches `classify` with no SHA-256 and the run fails) | Valid; fixed in d16ea07. `needs_memo` now fetches the memo for every year whose parameter file cites a COLA memo, and for missing years at or above the floor. Tests: `test_once_a_newer_year_has_a_file_older_cited_memos_are_still_checked`, `test_a_changed_memo_for_an_older_cited_year_is_still_reported`, `test_a_year_cited_to_another_source_needs_no_download`. |
| Security/remediation_recommended: memo links can probe runner services (any HTTP(S) host accepted, redirects unchecked) | Valid; fixed in d16ea07. Only HTTPS links on `usda.gov` or a subdomain are taken from the page; `fetch_url` refuses any other URL, and a redirect handler refuses a redirect off `usda.gov`. Tests: `test_links_and_fetches_off_usda_gov_are_refused` (plain HTTP, metadata IP, look-alike hosts), `test_a_redirect_off_usda_gov_is_refused`. |
| Observability/action_required: proof run lacks evidence that the test issue was closed | Valid; fixed. `proof.md` records #50's state after closing (`CLOSED`, completed, 2026-12-01T22:17:51Z, label `cola`) and the closing comment. |
| Correctness/action_required: FY2026 and FY2025 memos get no ticket despite no parameter file | Kept as a design decision, with an option added. The real page lists every year's memo back many years; Recount models FY2024 and FY2027 only, and a ticket per historical memo would bury the one that matters. Missing years older than the newest parameter file are listed as `skipped` with the reason in every run's output. Ticket #49 criterion 1 was clarified to say so (with a comment on #49). In 654f15c, `--since YEAR` lets the maintainer open tickets for older years (`test_since_opens_tickets_for_older_years_without_a_file`). The maintainer decides whether the default should change. |

## Loop 2 (at d16ea07): 2 still open, 2 resolved, 0 new

The two resolved findings are the `needs_memo` and the link/redirect findings. The two still open are the loop 1 texts unchanged, anchored at the old lines (`proof-open.txt:8`, `tools/cola_watch.py:213`), although `proof.md` was in the reviewed set. The reviewer's own summary for the new changes: "Nothing to comment."

## Loop 3 (at 654f15c, adds `--since`): 2 still open, 0 resolved, 0 new

Reviewer summary: "The new `--since` option is passed through the CLI, fetching, and classification paths consistently. I found no issues introduced by these changes." The same two carried-over findings, word for word, at the old line numbers.

## Result

Two loops (2 and 3) without progress on the two carried-over findings, so the local loop stops here, as AGENTS.md's quality gate requires. One is addressed by `proof.md`; the other is a design decision with an opt-in (`--since`) that the maintainer should confirm. The pull request's Qodo review is the arbiter. No Low findings were reported. No finding was dismissed.

Gate at 654f15c: `ruff check`, `ruff format --check`, `mypy` (75 files) clean; `pytest -q` 444 passed, 2 skipped (39 in `tests/tools/test_cola_watch.py`); `python -m tools.verify` 4/4.
