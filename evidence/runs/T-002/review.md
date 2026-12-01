# T-002 local Qodo review (quality gate)

Ticket: https://github.com/Prashant-thakur77/recount/issues/2
Command: `qodo review --base origin/t/1-repo-bootstrap --ticket <issue #2> --context-file <decisions> --extended` (Qodo CLI 2.9.1). Stacked on T-001.
Reviewers that ran: issue, compliance. Qodo reported no severity levels, so every finding was treated as at or above the gate threshold. None was dismissed.

## Loop 1 (trace 4a3a8a90982eb2d25b7fc9126d1add5c): 3 new

| # | Finding | Category | Outcome |
|---|---|---|---|
| 1 | Registry links can show newer rules (`/current/` URL for a dated snapshot) | Correctness | Fixed: links use `https://www.ecfr.gov/on/<ecfr_date>/...`; test checks every entry |
| 2 | Failed downloads leave mixed regulations | Reliability | Fixed: all sections are downloaded first, then every file is staged and swapped in with `os.replace`; tests show a failed write or a non-XML response leaves the old snapshot intact |
| 3 | Damaged XML hides all check results | Reliability | Fixed: malformed XML raises the parser's own `ParseError`, which `make verify` reports as a violation; tests added |

## Loop 2 (trace b10e8c953a843a0b480f1b873571008f): no findings

`0 new · 0 still open · 3 resolved · 0 dismissed`. Gate met. Low findings left for the maintainer: none.

## Reproducibility

Re-running `make regs-fetch` (eCFR date 2026-11-01) produced byte-identical files:

| File | SHA-256 |
|---|---|
| 273.9.xml | 2844334a27728b7bf87ee638b1f5d4f0d99b82e131821379440778fbb8cd588c |
| 273.10.xml | bb8c9f79b3e734d165b54485b4400b243443f1845ae318d122dfd86a3ff7da4e |
| 273.17.xml | 5a638022f26a67f73bf00435aa4558f49ed789e1ab602e710d575a2852aa3ec1 |

## Local checks at the gate

- `make lint`: ruff and mypy clean
- `make test`: 68 passed
- `make verify`: 4/4 invariants passed (no-attribution, constructed-label, agent-rules, registry)
- `python -m tools.regs.build_registry --check`: up to date (41 entries)

## PR review (Qodo on GitHub, PR #4) and Review Resolver

Review Resolver read the PR #4 session: `completed` at `835b7f5` (same code as the rebased head). Two findings were open and both were fixed:

| Finding | Fix |
|---|---|
| Malformed downloads can replace saved rules | Each download must parse as the requested section with at least one paragraph before anything is written |
| Failed refreshes can mix regulation snapshots | Snapshots are written whole into `regs/ecfr-snapshots/<digest>/`; `regs/ecfr` is a symlink switched by one atomic rename |

## Local review of those fixes (loops 3 to 7)

| Loop | Result | Trace |
|---|---|---|
| 3 | 1 new | 29033a776a7a01c7690486540a88f413 |
| 4 | 0 new, 1 still open | 5d32e1985bdd1639744f5ee53b5e6629 |
| 5 | 5 new, 1 still open | 4e4b8059044c512a89444786d48020b3 |
| 6 | 1 new, 6 still open, 0 resolved | (run on the loop 6 fixes) |
| 7 | 2 new, 7 still open, 0 resolved | (run on the loop 7 fixes) |

Every finding was fixed with a test:

| Finding | Fix |
|---|---|
| Readers lose the regulation snapshot (two-rename swap) | Replaced by the atomic symlink switch; `regs/ecfr` exists before and after every rename (test) |
| Concurrent refreshes can erase live rules | Refreshes hold an exclusive lock; cleanup never removes the live snapshot (tests) |
| Refreshes can interrupt registry reads | Builds and checks resolve the link once and read one snapshot; cleanup keeps the previous snapshot for readers that resolved before a switch (test) |
| Registry lacks Alaska and Guam amounts | Added 273.9(a)(1)(ii), (a)(1)(iii), (a)(2)(ii), (a)(2)(iii), (d)(1)(ii), (d)(1)(iii) |
| No citable entry for the $10 minimum | Added 273.10(e)(2)(ii)(B) |
| Standard deduction loses its cited excerpt | Added the parent `REG-273.9-d-1`, which the spec's example cites |
| Damaged metadata stops all verification | YAML errors are reported as a `registry` violation (test) |
| Verification accepts links to wrong rules | `SOURCE.yaml` URLs must equal the dated reader and API URLs for their section (test) |
| Windows verification fails at import | `fcntl` is imported only inside the refresh; verification imports with `fcntl` blocked (test) |

From loop 6 on, the local review stopped re-attributing fixed findings (0 resolved while each listed finding had a fix and a test; analysis mode `delta_scope_unavailable`). Under the gate's two-loop rule I stopped the local loop and handed the head to the PR review, which re-evaluates against the full repository.

Gate status: **NOT DONE** until the PR review of the new head completes with no open findings.

Local checks: `make lint` clean, `make test` 83 passed, `make verify` 4/4, registry up to date (49 entries).

## Adding 7 CFR 273.8 (needed by the engine's asset test)

The engine's asset test must cite 7 CFR 273.8, which was not saved. It is now part of the snapshot (`REG-273.8-a`, `REG-273.8-b`). The official 273.8 text exposed three parser cases, each fixed with a test: a repeated designation (two consecutive "(iv)" in (e)(2)); items run together ("(i) …; (ii) …" then a paragraph "(iii)" in (e)(20)); and roman "(i)" directly after letter "(h)", told apart because lettered paragraphs open with an italic heading. The download validation caught the first two by refusing to publish. Re-fetching left 273.9, 273.10 and 273.17 byte-identical, and no existing excerpt changed.

Local loops on this work: trace for loop 8 found 4 (verbatim test reused the parser; incomplete downloads could publish; cleanup could race a slow reader; wrongly shaped `SOURCE.yaml` crashed verification). Fixed: an independent verbatim test over the raw XML; the fetcher requires every citation in `registry.sources.yaml`; readers hold a shared lock and refresh plus cleanup an exclusive one (a test shows a refresh waits for a reader); metadata shape errors are reported. Loop 9 found 1 more (read-only checkouts cannot take the lock), fixed: readers skip the lock when the lock file cannot be created. Loop 9 listed the four loop-8 findings as still open at their old line numbers; each has a fix and a test, so the local loop stopped and the PR review takes over.

Local checks: `make lint` clean, `make test` 95 passed, `make verify` 4/4, registry up to date (51 entries).

## PR review of `45a6956` (5 findings) and follow-up local loops 10 and 11

| Finding | Fix |
|---|---|
| Readers can race a regulation refresh | The lock is now an `flock` on the `regs` directory through a read-only descriptor: every reader takes the shared lock without write access, and no lock file exists |
| Refetching cannot repair damaged rules | A snapshot whose bytes no longer match is never reused. The good copy is published under a fresh name, the link is switched, and the damaged one is cleaned up once no longer live |
| Territory income standards appear absent | Titles of 273.9(a)(1)(i) and (a)(2)(i) name Guam and the Virgin Islands |
| Oversized downloads exhaust fetch memory | Responses capped at 8 MB, and gzip output capped at 8 MB |
| The first wage rule cannot be cited | The parser indexes an inline first item (273.9(b)(1)(i)) with the paragraph that contains it |
| (local) Incomplete gzip downloads can be saved | A gzip stream must reach its trailer, so its CRC is checked |
| (local) A damaged snapshot can block refresh | A non-directory at a snapshot path is treated as damaged |
| (local) Failed repairs break the live snapshot | Repairs no longer delete anything before the new copy is live (test) |
| (local) Refreshes can leave the registry stale | `make regs-fetch` rebuilds the registry after fetching |
| (local) Bad source entries crash verification | A malformed `registry.sources.yaml` is reported as a violation (tests) |

Loop 11 again listed three loop-10 findings as still open at their old line numbers; each has a fix and a test. Handed to the PR review. Local checks: 106 passed, 4/4 invariants, registry up to date.

## PR review of `96df0cb` (2 findings) and local loop 12

| Finding | Fix |
|---|---|
| A broken link blocks regulation refreshes | Cleanup compares snapshot entries by name (reading the live link, never resolving), so a symlink loop cannot stop it (test) |
| Refreshes can leave the registry stale | `build_registry` holds the shared snapshot lock across building and writing (test checks the write happens before the unlock) |
| (local) Damaged snapshots can block repair | Any entry that cannot be read as a regular file counts as damage, and a fresh copy is published (tests: dangling link, loop, directory) |

Loop 12 still listed "Refreshes can leave the registry stale" at its old line; it is fixed and tested. Local checks: 111 passed, 4/4 invariants, registry up to date.
