# T-004 local Qodo review (quality gate)

Ticket: https://github.com/Prashant-thakur77/recount/issues/7
Command: `qodo review --base origin/t/5-fy2027-params --ticket <issue #7> --context-file <decisions> --extended` (Qodo CLI 2.9.1). Stacked on T-003 (PR #6).

| Loop | Result | Trace |
|---|---|---|
| 1 | 3 new | see t004-review-1 |
| 2 | 1 new, 3 resolved | see t004-review-2 |
| 3 | 1 new (informational), 1 resolved | see t004-review-3 |

## Findings

| Finding | Level | Outcome |
|---|---|---|
| Installed engine cannot calculate benefits (wheel lacked parameters and registry) | action required | Fixed: the wheel bundles `engine/params` and the registry under `recount_engine/data`; lookups prefer it. A test builds the wheel, unpacks it outside the repo and calculates the CBPP household with excerpts. |
| Unknown exemptions cause false asset denials | action required | Fixed: assets over the limit with categorical eligibility unknown return INCONCLUSIVE (273.8(a) could exempt the unit), not INELIGIBLE. Tests for both cases. |
| Impossible households receive benefits | remediation recommended | Fixed: `Household` rejects more elderly or disabled members than people. |
| Source-built wheels lose regulation text | remediation recommended | Fixed: the sdist carries the registry and a build hook bundles whichever copy exists; the wheel test now covers both build routes. |
| Failed wheel builds in tests hide uv's error output | informational | Left unchanged (below the gate threshold). Listed here for the maintainer. |

Gate: met (no finding at or above Medium remains). No finding was dismissed.

## Local checks

- `make lint`: ruff and mypy clean
- `make test`: 287 passed (18 golden households, 4 property tests with hypothesis, wheel build from checkout and from sdist)
- `make verify`: 4/4 invariants passed; registry up to date (52 entries)

## PR review (Qodo on GitHub, PR #8) and Review Resolver

Review of `becfadc` (same code as the rebased head `80405d1`): 3 open findings to fix, 1 already outdated, 2 informational.

| Finding | Fix |
|---|---|
| Households that cannot qualify come back undecided | A definite ineligible finding decides the status even when another input is unknown; the unknowns stay listed (test) |
| Uncapped shelter cites a cap as its source | The shelter line cites the cap only when the cap applied, otherwise the 50% income share (test) |
| Root tests cannot import their tools | pytest adds the repo root to its path; `pytest tests/tools` passes on its own |
| Explanation lines omit the parameter path they rest on | Marked outdated by Qodo; lines that use no table value carry no parameter path |
| Source builds can bundle a stray regulation registry; failed wheel builds hide uv output | Informational, left unchanged and listed for the maintainer |

Local review of these fixes: 0 new; only the informational item still listed. Local checks: 300 passed, 4/4 invariants.
