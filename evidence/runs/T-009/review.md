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

## PR review round 2 (Qodo)

| Finding | Outcome |
|---|---|
| Stale URL policies block public access (`infra/aws-setup.sh`) | Fixed. Setup no longer trusts a statement because of its name: it removes `public-url` and `public-invoke` (ignoring "not found") and adds both again with the anonymous-access definitions on every run. Tests: `test_setup_replaces_the_public_access_statements_even_when_present`, `test_setup_adds_the_public_access_statements_when_there_are_none`. |
| Rollback fails after repeated bad deploys (`.github/workflows/deploy.yml`) | Fixed. Before deploying, the job tags the live image `keep-rollback` (new `infra/keep-image.sh`, which retags by putting the image's manifest again, as the ECR guide does). After a passing smoke test it tags the new image `keep-live`. The lifecycle policy's new priority-1 rule matches `keep-` tags, and ECR does not let a lower-priority rule expire an image a higher rule matches, so neither image is ever expired. If the live image is already gone, the job stops before deploying. Tests run the steps against a fake AWS CLI: `test_the_live_image_is_tagged_so_the_lifecycle_rule_keeps_it`, `test_a_tag_the_image_already_has_is_not_an_error`, `test_no_deploy_starts_without_an_image_to_roll_back_to`, `test_a_release_that_passes_is_kept_as_the_live_image`, `test_the_lifecycle_rule_never_expires_the_live_or_rollback_image`. |
| Rollback can race a stalled update (`.github/workflows/deploy.yml`) | Fixed. The rollback step polls `LastUpdateStatus` (up to 10 minutes) and restores the image only once the update in flight has finished; if it never finishes, the step fails, saying to restore the image by hand. Tests: `test_the_rollback_waits_for_an_update_still_in_progress`, `test_a_rollback_that_cannot_start_fails_loudly`. |

The setup changes (lifecycle rule, rewritten permissions) reach AWS only when the maintainer reruns `infra/aws-setup.sh`. The new deploy steps have not run against the live function yet. Failing tests were committed first. `make lint`, `make test`, `make verify` clean.
