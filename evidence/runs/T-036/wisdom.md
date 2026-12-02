# T-036 investigation (Codebase Wisdom)

Ticket: https://github.com/Prashant-thakur77/recount/issues/49
Tools: Qodo CLI 2.9.1 `codebase grep` (pattern `cola|COLA` on `t/25-reference-shelter-rounding`) and `codebase list-prs`.

## What the tools showed

- `cola` appears in the `cola` issue form (`.github/ISSUE_TEMPLATE/cola.yml`: title "COLA FY", `labels: ["cola"]`), the Makefile `params` target, `tools/params/cola_memo.py`, the golden households' FY2027 source anchor, and `engine/params/fy2027.json` / `data/sources/usda/SOURCES.json`. No existing watcher, workflow or issue-opening code: T-036 starts from nothing.
- `list-prs`: every earlier ticket is an open, stacked pull request; none touches `.github/workflows/` beyond `ci.yml` and `deploy.yml`. No earlier PR opened issues from code, so there is no prior pattern for it.

## Reuse and decisions

| Existing piece | How cola-watch uses it |
|---|---|
| `engine/params/fy*.json` `sources` (url, sha256, retrieved) | The record of what Recount has. A year whose file cites a `USDA-COLA-*` source is compared by SHA-256; FY2024 cites the QC technical documentation, so it is "known" without a download. |
| `cola` issue form | Same label (`cola` only) and the same title stem ("COLA FY"). The form's criteria (sources, schema, `make verify`, dated table selection, no drop) are carried into the generated body, plus the golden and E1 checks. |
| `ready-for-agent` (SPEC section 10, factory runner on `t/29-factory-runner`) | Not applied. The maintainer releases tickets to the factory one at a time; the runner would otherwise start a coding agent on parameters that must be checked against a source first (AGENTS.md rule 3). |
| Workflow style in `ci.yml` / `deploy.yml` | Same pinned action SHAs (`actions/checkout@11d5960…`, `astral-sh/setup-uv@d0cc045…`), a top-level `permissions` block, a concurrency group, and configuration through `env` rather than inline expressions. |
| `tools/qc/download.py` | Same fetch pattern: plain User-Agent, a size limit, fail on mismatch. |
