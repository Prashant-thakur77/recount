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
