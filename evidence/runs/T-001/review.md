# T-001 local Qodo review (quality gate)

Ticket: https://github.com/Prashant-thakur77/recount/issues/1
Command: `qodo review --base origin/main --ticket <issue #1> --context-file <decisions> --extended` (Qodo CLI 2.9.1), run on the branch before push.
Base: `38800db` (origin/main). Reviewers that ran: issue, compliance.

Qodo reported no severity levels in these runs, so every finding marked `remediation_recommended` or `action_required` was treated as at or above the gate threshold. None was dismissed.

## Loop 1 (trace c2e0875150bbe1503b7b4152935619f1): 8 new

| # | Finding | Category | Outcome |
|---|---|---|---|
| 1 | Project spec is never committed (`.gitignore` ignores `docs/PLAN.md`) | Maintainability | Fixed: committed `docs/SPEC.md` (plan sections 3 to 10, 13, 14 without external project names); ticket AC3 updated with the reason |
| 2 | Benefit safety gates appear active when absent (`AGENTS.md` names `benefit-delta` and `repro-first` jobs that do not exist yet) | Correctness | Fixed: AGENTS.md says the jobs arrive in T-025 and T-026 and are checked by hand until then |
| 3 | Empty rule headings pass the rules check | Correctness | Fixed: each rule must have non-empty Where, Rule and Why; tests added |
| 4 | Attribution in the lockfile escapes checks (suffix allow-list) | Correctness | Fixed: every tracked file is scanned; binary files skipped by content |
| 5 | Unreadable files pass attribution checks | Reliability | Fixed: unreadable or non-UTF-8 files are reported as violations; test added |
| 6 | Other attribution credits evade the gate (only Claude-specific patterns) | Correctness | Fixed: shared patterns in `tools/verify/attribution.py` cover any AI tool plus credit, thanks and acknowledgement lines; CI commit check uses the same patterns |
| 7 | A negative label (`NOT_CONSTRUCTED`) passes the data check | Correctness | Fixed: line 1 must open with `CONSTRUCTED` as a word; tests added |
| 8 | Mutable action tags can change CI code | Security | Fixed: actions pinned to commit SHAs |

## Loop 2 (trace e474e0dd87e1662704a0d8cecb664e90): 3 new, 8 resolved

| # | Finding | Category | Outcome |
|---|---|---|---|
| 9 | Spec keeps naming an external project | Correctness (action required) | Fixed: the E2 oracle and the rounding-fix anchor are described generically; a remaining pattern name removed |
| 10 | PR commits can bypass the attribution check (record separator inside a message) | Security | Fixed: messages read one commit at a time with `rev-list` and `cat-file`; regression test added |
| 11 | The engine spec can miss asset ineligibility | Correctness | Fixed: spec step 0 adds an asset test that returns INCONCLUSIVE when assets are unknown or a state option decides |

## Loop 3 (trace 33dce88f768b8aee8fdcf9957b08e304): no findings

`0 new · 0 still open · 4 resolved · 0 dismissed`. Gate met.

Low findings left for the maintainer: none reported.

## Local checks at the gate

- `make lint`: ruff and mypy clean
- `make test`: 36 passed
- `make verify`: 3/3 invariants passed

## PR review (Qodo on GitHub, PR #3) and Review Resolver

Review Resolver read the review session through `qodo read pr-review-session findings`: status `completed`, reviewed commit `59a8f4e` (the PR head at the time). Five earlier findings were already `implemented` or `outdated`. Three were open, all `remediation_recommended`:

| Finding | Category | Outcome |
|---|---|---|
| Appeals can use the wrong lookback window | Correctness | Fixed: SPEC section 6 step 3 fixes each household's anchor date and 12-month window under 7 CFR 273.17(a)(1), (b) and (c)(2) before rows are selected; judicial actions or missing dates are INCONCLUSIVE |
| Skill links make verification fail | Reliability | Fixed: tracked symlinks are skipped (their targets are scanned as files); regression test with a directory symlink |
| Some binary data fails verification | Reliability | Fixed: a file containing NUL anywhere is binary; regression test with the first NUL after byte 8,192 |

The local review of these fixes was clean (trace bb06a1c3fc3c6ff159bf483d07ee1744). No finding status was changed by hand; Qodo re-attributes them on the next PR review.

### PR review of head e12dfcb (requested with `/review`)

The review of `e12dfcb` completed with all eight earlier findings implemented or outdated, plus two new ones:

| Finding | Level | Outcome |
|---|---|---|
| Appellants lose eligible restoration months | action required | Fixed: the appellant's anchor is the earliest of restoration request, fair-hearing request and agency notification or discovery |
| Anchor-month underpayments go uncounted | remediation recommended | Fixed, then refined after the local review (two loops): the window follows the regulation for each anchor type. 7 CFR 273.17(b) counts in months for discovery anchors (anchor month plus the 12 before it); 273.17(a)(1) and (c)(2) count from the date for request and fair-hearing anchors. Ledger rows carry the issuance date and the rule that admitted them. Earlier records move an anchor only if they concern this loss. |

Local review loops on these fixes: trace 144221def590b0e96044bd034ec62fb6 (2 findings, both fixed above), then trace 0371305791ff0d393c90e95c10ce197b (clean, 3 resolved).
