# T-037 local Qodo review (quality gate)

Ticket: https://github.com/Prashant-thakur77/recount/issues/30. Command: `qodo review --base origin/t/29-factory-runner --ticket <issue> --context-file <decisions and notes> --extended` (this branch is stacked on T-035-runner).

## Loop 1: 3 findings

| Finding | Level | Outcome |
|---|---|---|
| The Codebase Wisdom box names a placeholder path that does not exist | remediation recommended | Fixed: the label no longer shows a path, and a new test requires every file path written in a label to exist |
| Unquoted Mermaid nodes escape the ref check | remediation recommended | Fixed: the parser finds every shape, quoted or not and inline in edges, and skips text inside quoted labels (test on a sample) |
| A test name promises a pull-request filter it does not apply | informational | Fixed: renamed `test_every_job_in_ci_yml_is_in_the_diagram` |

## Loop 2: 1 new finding, 3 resolved

| Finding | Level | Outcome |
|---|---|---|
| Node ids starting with `style`, `click` or `end` were skipped by the keyword filter | remediation recommended | Fixed: keywords match only as whole words followed by a space (`end` only alone); the sample test covers `stylist`, `clickhouse` and `endpoint` |

## Loop 3: clean

No findings; 1 resolved. No finding was dismissed. No Low findings are left.

## Other checks

- Mermaid 11.4.1 parses the diagram (`mermaid-parse.txt`, with a negative control that fails).
- Seven mutations of the diagram (a renamed job, a dropped planned mark, a wrong ref file, a broken chain, a missing ref, a placeholder path in a label, an unreferenced unquoted box) each make at least one test fail.
