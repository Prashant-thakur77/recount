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

## PR review (Qodo, PR #33 at 8eb075b)

| Finding | Fix |
|---|---|
| Removing the head hides truncation | `verify` now fails when the head file is missing (test cuts the chain and deletes the head) |
| New appends can conceal deleted entries | Appends run under a file lock and check that the head names the chain's last entry; a cut chain or a missing head is refused. `repair-head` only moves forward a head that names an entry still in the chain, or an `--anchor` hash a person supplies (tests) |
| Lookback runs write no ledger entries and publish no anchor | The lookback run (PR for issue #34, stacked on this one) writes the ledger and publishes `ledger_head` in its `lookback.json`. `ledger verify --anchor <hash>` checks that a hash kept outside the ledger is still in the chain, which catches a cut chain whose head was rewritten to match (test) |
| Non-JSON amounts enter valid ledgers | `canonical` refuses NaN and infinity; the verifier rejects those tokens (tests) |
| Duplicate fields evade edit detection | Each line must be exactly the canonical JSON of its entry, and duplicate keys are rejected while parsing (tests for duplicate key, NaN, re-encoded line) |
| Deep entries crash the audit command | `RecursionError` is reported as a break at that line (test with 100,000 levels) |
| Two writers can break a valid chain | One writer at a time through a lock file; the cached tail is reused only while the head still matches it; head temp files are unique (tests with two instances and four processes) |

Local: 32 ledger and lookback tests pass; lint, mypy and verify clean.

## PR review round 2 (Qodo, PR #33 at fe3313a)

| Finding | Fix |
|---|---|
| A later append can extend a cut chain | The cached tail is reused only while the head matches it and the file is still the size this writer left it; a long-lived writer whose ledger was cut is refused (test) |
| Audits can reject a clean concurrent append | Verification takes a shared lock (creating nothing when no writer ever ran), so the ledger and its head are read as one state; the CLI prints the count and head from the same pass (tests) |
| Large ledgers can exhaust audit memory | Verification streams the file line by line and keeps only the running hash and an anchor flag; nothing reads the whole ledger into memory (test) |
| Escaped Unicode can crash verification | Already reported, not raised: `UnicodeEncodeError` is a `ValueError` and was caught. A test with an escaped lone surrogate now proves it |
| Valid entries with U+2028 fail verify | Lines are split on `\n` only, so U+2028, U+2029 and U+0085 inside a payload stay inside it (test appends and re-reads through a fresh writer) |
| A malformed head passes verification | The head's seq must be an integer and not a boolean, and its hash a string (tests) |

Local: 40 ledger and state tests pass; lint, mypy and verify clean.

## Qodo PR review of 9cb9b26

| Finding | Outcome | Test | Red commit |
|---|---|---|---|
| First writes can appear to be missing (`lookback/ledger.py`, Medium, remediation recommended) | Fixed: the missing-ledger check moved from `audit()` into `_audit()`, so it runs under the shared lock. A verifier racing the first append now waits for the writer and audits the finished entry instead of reporting a missing ledger | `test_verification_waits_for_a_first_write_in_progress` | 7c97da3 |

Local Qodo gate on the fix, two loops: loop 1 raised two test findings (the test could pass without the reader reaching the lock; a failed append could leave the reader blocked). Both fixed in the red commit before it was pushed: a `flock` shim signals when the audit reaches the shared lock, so the old early return fails the test every time; the reader is a daemon thread; the writer lock is released in a `finally`. Loop 2: 2 resolved, 1 informational left unchanged for the maintainer (the test reads `broken` and `head_hash` through `getattr`).

Local: 447 passed, 2 skipped; lint, mypy and verify clean.
