# T-021 local Qodo review (quality gate)

Ticket: https://github.com/Prashant-thakur77/recount/issues/27

| Loop | Result |
|---|---|
| 1 | 7 new |
| 2 | 1 new, 1 still open (stale), 6 resolved |
| 3 (fixes for loop 2) | not re-run; the remaining open item quotes code that no longer exists |

| Finding | Fix |
|---|---|
| Hash-only tampering goes untested | Added a test that edits only `hash` |
| Correction payload can name a different seq | `correct()` refuses `corrects`/`reason` in the payload |
| Documented ledger command has no installed entry point | The command is documented as `python -m lookback.cli ledger verify` (and `make ledger-verify`); the ticket was updated. Loop 2 still quoted the old `prog="recount"` text, which no longer exists: stale |
| Deleted final entries pass verification | A `.head` file records the last seq and hash; truncation is reported (test) |
| Malformed ledger values crash verification | Non-objects, invalid UTF-8 and bad JSON are reported as breaks (tests) |
| Incomplete records pass ledger checks | Every declared field is required with its type; extra fields are rejected (tests) |
| Large lookback runs repeatedly parse history | `append` caches the tail; 5,000 appends verified in a test |
| Interrupted appends leave an intact chain broken (loop 2) | The head is written atomically; `ledger repair-head` re-anchors it only when every entry verifies (tests show it is refused on a tampered chain) |

Local: 21 ledger tests pass; lint, mypy and verify clean.
