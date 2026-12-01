# T-009 local Qodo review (quality gate)

Ticket: https://github.com/Prashant-thakur77/recount/issues/15

Loop 1: 3 findings, all fixed.

| Finding | Fix |
|---|---|
| Cold-start errors fail the deploy check | The smoke test retries 5xx responses with backoff; 4xx still fail at once |
| A broken calculator UI passes smoke | The UI check requires the root element, fetches the page's script bundle and checks it contains the calculator (test: a title-only page fails) |
| Interrupted setup can leave the URL closed | `infra/aws-setup.sh` re-applies both public-access statements on every run when missing; a second run on the live function was a no-op |

The live URL passes 3/3 after the fixes (`smoke-live.txt`).

## PR review (Qodo)

| Finding | Outcome |
|---|---|
| Existing private URLs stay inaccessible (`infra/aws-setup.sh`) | Fixed. Setup reads the URL's `AuthType`: it creates a public URL when there is none and switches an existing `AWS_IAM` URL to `NONE`; a public URL is left alone. Tests run the script against a fake AWS CLI (`test_setup_opens_an_existing_private_function_url`, plus the create and unchanged cases). |
| Deploys silently stop when a variable is missing (`.github/workflows/deploy.yml`) | Fixed. The job-level `if` is gone; the first step fails the run, naming each missing repository variable. Tests run that step with each variable removed. |
| A failed smoke test leaves bad code live (`.github/workflows/deploy.yml`) | Fixed. The job records the live image digest (`Code.ResolvedImageUri`) before deploying. If the deploy or the smoke test fails, a final step restores that image, waits for the update and smoke-tests the restored release; the run still fails. Test: `test_a_failed_release_is_rolled_back_to_the_recorded_image` (step order and conditions). The rollback path has not run against the live function yet. |

Failing tests were committed first, then the fix. `make lint`, `make test`, `make verify` clean.
