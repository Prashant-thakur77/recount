# T-009 deploy record

- Host: AWS Lambda (container image, AWS Lambda Web Adapter), region us-east-1, function `recount`, 1024 MB, 30 s timeout. Chosen by the maintainer instead of Google Cloud Run; no Google Cloud resources were created.
- Public URL: https://wtj22yx2vawpnirdv65en7apim0nxqiy.lambda-url.us-east-1.on.aws/
- First deploy: `infra/aws-setup.sh` on 2026-12-02 from the image built from this branch.
- Continuous deploy: `.github/workflows/deploy.yml` on pushes to `main`, authenticated through GitHub OIDC. The role `recount-github-deploy` trusts only `repo:Prashant-thakur77/recount:ref:refs/heads/main`, and can only push to the `recount` ECR repository and update the `recount` function. No access key is stored in GitHub.
- Smoke test of the live URL (`python -m tools.smoke <url>`): see `smoke-live.txt` (3/3 passed, `allotment_cents=67300`).
