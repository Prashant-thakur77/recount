# T-009 deploy record

- Host: AWS Lambda (container image, AWS Lambda Web Adapter), region us-east-1, function `recount`, 1024 MB, 30 s timeout. Chosen by the maintainer instead of Google Cloud Run; no Google Cloud resources were created.
- Public URL: https://wtj22yx2vawpnirdv65en7apim0nxqiy.lambda-url.us-east-1.on.aws/
- First deploy: `infra/aws-setup.sh` on 2026-12-02 from the image built from this branch.
- Continuous deploy: `.github/workflows/deploy.yml` on pushes to `main`, authenticated through GitHub OIDC. The role `recount-github-deploy` trusts only `repo:Prashant-thakur77/recount:ref:refs/heads/main`, and can only push to the `recount` ECR repository and update the `recount` function. No access key is stored in GitHub.
- Smoke test of the live URL (`python -m tools.smoke <url>`): see `smoke-live.txt` (3/3 passed, `allotment_cents=67300`).

## Redeploy of the stack tip, 2026-12-02

- Image built from `t/48-reliability` at `4ec46a9` (lookback, Who else, caseworker queue, invariants, Reliability page) and pushed as `recount:4ec46a9fb93f`.
- `infra/aws-setup.sh` rerun first, so the ECR lifecycle rule that never expires `keep-` images and the rewritten public-URL permissions are live.
- Same steps as the deploy job: the previous live image was tagged `keep-rollback`, the function was updated and waited on, the live URL was smoke-tested (`smoke-live-4ec46a9.txt`: 4/4 passed, including the published lookback's hash and totals checks), and the new image was tagged `keep-live`.
- This was a manual deploy from a branch, because nothing has been merged to `main` yet; once the stack is merged, the deploy job takes over.

## Redeploy of the final stack tip, 2026-12-02

- Image built from `t/67-final-appeal-a022` at `f6de510`, pushed as `recount:f6de510d7427`. It adds the T-013 fix (homeless verified costs), appeal A-022, the verification list, and the preview label on both lookbacks.
- Same steps as before: the previous live image was tagged `keep-rollback`, the function was updated and waited on, and the new image was tagged `keep-live`. The live smoke test passed 4/4, with both published lookbacks matching their hashes and totals (`smoke-live-f6de510.txt`).

## Redeploy of `1853320` (2026-12-02)

- The stack tip `t/72-readme-setup-gaps` at `1853320` (T-038's review rounds and T-041), image `recount:18533208bb95`.
- Same steps as before: the previous live image was tagged `keep-rollback`, the function was updated and waited on, and the new image was tagged `keep-live`. The live smoke test passed 4/4, with both published lookbacks (A-001 and A-022, both previews) matching their hashes and totals (`smoke-live-1853320.txt`).

## Redeploy of `932ecde` (2026-12-02)

- The stack tip `t/72-readme-setup-gaps` at `932ecde`, after the PR review fixes for the ledger (#33), Who else and the caseworker queue (#44), the invariants (#47), the Reliability page (#51) and the calculator's keyboard retry (#14) were merged up the stack. Image `recount:932ecdeb17c0`.
- Same steps as before: the previous live image was tagged `keep-rollback`, the function was updated and waited on, and the new image was tagged `keep-live`. The live smoke test passed 4/4, with both published lookbacks matching their hashes and totals (`smoke-live-932ecde.txt`). The live lookback endpoints now name the run they come from (`run`, the sha256 of `lookback.json`).
