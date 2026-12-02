# T-036 end-to-end proof: cola-watch opens a real `cola` ticket

Ticket: https://github.com/Prashant-thakur77/recount/issues/49

## What was run

1. `proof-open.txt`: cola-watch against the constructed fixture page `tests/fixtures/cola_watch/page-new-memo.html`, the constructed stand-in FY2028 memo and the committed FY2027 memo, with `--repo Prashant-thakur77/recount` (not `--dry-run`) and a title prefix that marks the run as a proof. It opened **https://github.com/Prashant-thakur77/recount/issues/50**, labelled `cola`, titled "cola-watch dry run (fixture): COLA FY2028: add engine/params/fy2028.json from the USDA memo". The body is the same as the one in `dry-run.txt` (numbered acceptance criteria, SHA-256 marker).
2. `proof-no-duplicate.txt`: the same command again while #50 was open. It found the marker in #50's body and reported "Already open as https://github.com/Prashant-thakur77/recount/issues/50; not opening". No second issue was created.
3. #50 was then closed with a comment that it was the dry-run proof.

These runs used the code at commit 543592c. The review fixes made after it (usda.gov-only links and redirects, checking every year that cites a memo, the `--since` option) do not change the classification or the issue: `dry-run.txt` was regenerated after them, and the only difference from the run before them is the wording of the "skipped" reason on the FY2026 and FY2025 lines ("older than FY2027, the oldest year watched" instead of "older than the newest parameter file (FY2027)").

## State of #50 after closing (`gh issue view 50`, 2026-12-01)

| Field | Value |
|---|---|
| State | CLOSED (completed) at 2026-12-01T22:17:51Z |
| Labels | `cola` |
| Closing comment | "Closing: this issue was the end-to-end proof for T-036 (#49). cola-watch opened it from the constructed fixture page tests/fixtures/cola_watch/page-new-memo.html and a stand-in FY2028 memo; USDA has not published an FY2028 memo. A second run while it was open reported it as already open and opened nothing. No parameter work is needed." |

The `cola` label already existed in the repository; nothing was created for it.

## Live check

`live-check.txt`: the default page `https://www.fns.usda.gov/snap/allotment/cola` returned **HTTP 403** (Akamai "Access Denied") to this machine's network, and so did the committed FY2027 memo URL on www.usda.gov. cola-watch exited 2 with the reason, as designed. It sends a plain `recount-cola-watch` User-Agent and does not retry in another form.

**INCOMPLETE:** no run has read the live USDA page, so the default page URL and its link layout are not confirmed against the real page. The workflow cannot be dispatched from a pull request branch (scheduled and manual runs use the default branch), so the first GitHub-hosted run happens after merge. If USDA also refuses GitHub's runners, the job fails loudly every week with the 403 reason; the maintainer then decides on another source (for example a committed copy of the page) or a different page URL via `--page`.
