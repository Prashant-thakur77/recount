# T-009 local Qodo review (quality gate)

Ticket: https://github.com/Prashant-thakur77/recount/issues/15

Loop 1: 3 findings, all fixed.

| Finding | Fix |
|---|---|
| Cold-start errors fail the deploy check | The smoke test retries 5xx responses with backoff; 4xx still fail at once |
| A broken calculator UI passes smoke | The UI check requires the root element, fetches the page's script bundle and checks it contains the calculator (test: a title-only page fails) |
| Interrupted setup can leave the URL closed | `infra/aws-setup.sh` re-applies both public-access statements on every run when missing; a second run on the live function was a no-op |

The live URL passes 3/3 after the fixes (`smoke-live.txt`).
