#!/usr/bin/env bash
# One-time AWS setup for Recount's deploy job, run by the maintainer. Idempotent.
#
# Creates: an ECR repository, a Lambda function running the container image (through the AWS
# Lambda Web Adapter) with a public function URL, and a GitHub OIDC deploy role that only the
# `main` branch of this repository can assume. No access key is stored anywhere.
#
#   REPO=owner/recount ./infra/aws-setup.sh          (needs an existing local image recount:local)
set -euo pipefail
: "${REPO:?set REPO=owner/name}"
REGION="${AWS_REGION:-us-east-1}"
NAME="${NAME:-recount}"
ACCOUNT=$(aws sts get-caller-identity --query Account --output text)
REGISTRY="${ACCOUNT}.dkr.ecr.${REGION}.amazonaws.com"
IMAGE="${REGISTRY}/${NAME}:bootstrap"

aws ecr describe-repositories --repository-names "$NAME" --region "$REGION" >/dev/null 2>&1 ||
  aws ecr create-repository --repository-name "$NAME" --region "$REGION" \
    --image-scanning-configuration scanOnPush=true >/dev/null
# Rule 1 matches the live and rollback images (tags keep-live and keep-rollback, set by the deploy
# job through infra/keep-image.sh). An image a rule matches cannot be expired by a lower-priority
# rule, and two tags never mark more than two images, so neither is ever expired. Rule 2 keeps
# the last 10 of everything else.
aws ecr put-lifecycle-policy --repository-name "$NAME" --region "$REGION" --lifecycle-policy-text \
  '{"rules":[{"rulePriority":1,"description":"never expire the live or rollback image","selection":{"tagStatus":"tagged","tagPrefixList":["keep-"],"countType":"imageCountMoreThan","countNumber":2},"action":{"type":"expire"}},{"rulePriority":2,"description":"keep the last 10 images","selection":{"tagStatus":"any","countType":"imageCountMoreThan","countNumber":10},"action":{"type":"expire"}}]}' >/dev/null

aws ecr get-login-password --region "$REGION" | docker login --username AWS --password-stdin "$REGISTRY" >/dev/null
docker tag recount:local "$IMAGE"
docker push "$IMAGE" >/dev/null

EXEC_ROLE="${NAME}-lambda-exec"
if ! aws iam get-role --role-name "$EXEC_ROLE" >/dev/null 2>&1; then
  aws iam create-role --role-name "$EXEC_ROLE" --assume-role-policy-document \
    '{"Version":"2012-10-17","Statement":[{"Effect":"Allow","Principal":{"Service":"lambda.amazonaws.com"},"Action":"sts:AssumeRole"}]}' >/dev/null
  aws iam attach-role-policy --role-name "$EXEC_ROLE" \
    --policy-arn arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole
  sleep 10  # IAM propagation before Lambda can assume the new role
fi
EXEC_ARN=$(aws iam get-role --role-name "$EXEC_ROLE" --query Role.Arn --output text)

if ! aws lambda get-function --function-name "$NAME" --region "$REGION" >/dev/null 2>&1; then
  aws lambda create-function --function-name "$NAME" --region "$REGION" --package-type Image \
    --code ImageUri="$IMAGE" --role "$EXEC_ARN" --memory-size 1024 --timeout 30 \
    --architectures x86_64 >/dev/null
  aws lambda wait function-active-v2 --function-name "$NAME" --region "$REGION"
fi
URL_AUTH=$(aws lambda get-function-url-config --function-name "$NAME" --region "$REGION" \
  --query AuthType --output text 2>/dev/null || echo "")
if [[ -z "$URL_AUTH" ]]; then
  aws lambda create-function-url-config --function-name "$NAME" --region "$REGION" --auth-type NONE >/dev/null
elif [[ "$URL_AUTH" != "NONE" ]]; then
  # An existing URL that needs signed (AWS_IAM) requests would fail the public smoke test.
  aws lambda update-function-url-config --function-name "$NAME" --region "$REGION" --auth-type NONE >/dev/null
fi
# Public access is rewritten on every run: each statement is removed (if present) and added again,
# so a statement with the right name but a stale principal or condition never blocks the URL,
# and an interrupted run is repaired by the next one.
aws lambda remove-permission --function-name "$NAME" --region "$REGION" \
  --statement-id public-url >/dev/null 2>&1 || true
aws lambda add-permission --function-name "$NAME" --region "$REGION" --statement-id public-url \
  --action lambda:InvokeFunctionUrl --principal '*' --function-url-auth-type NONE >/dev/null
aws lambda remove-permission --function-name "$NAME" --region "$REGION" \
  --statement-id public-invoke >/dev/null 2>&1 || true
aws lambda add-permission --function-name "$NAME" --region "$REGION" --statement-id public-invoke \
  --action lambda:InvokeFunction --principal '*' --invoked-via-function-url >/dev/null
URL=$(aws lambda get-function-url-config --function-name "$NAME" --region "$REGION" --query FunctionUrl --output text)

OIDC="token.actions.githubusercontent.com"
OIDC_ARN="arn:aws:iam::${ACCOUNT}:oidc-provider/${OIDC}"
aws iam get-open-id-connect-provider --open-id-connect-provider-arn "$OIDC_ARN" >/dev/null 2>&1 ||
  aws iam create-open-id-connect-provider --url "https://${OIDC}" --client-id-list sts.amazonaws.com >/dev/null

DEPLOY_ROLE="${NAME}-github-deploy"
TRUST=$(cat <<JSON
{"Version":"2012-10-17","Statement":[{"Effect":"Allow","Principal":{"Federated":"${OIDC_ARN}"},
 "Action":"sts:AssumeRoleWithWebIdentity","Condition":{
 "StringEquals":{"${OIDC}:aud":"sts.amazonaws.com","${OIDC}:sub":"repo:${REPO}:ref:refs/heads/main"}}}]}
JSON
)
aws iam get-role --role-name "$DEPLOY_ROLE" >/dev/null 2>&1 ||
  aws iam create-role --role-name "$DEPLOY_ROLE" --assume-role-policy-document "$TRUST" >/dev/null
aws iam update-assume-role-policy --role-name "$DEPLOY_ROLE" --policy-document "$TRUST"
POLICY=$(cat <<JSON
{"Version":"2012-10-17","Statement":[
 {"Effect":"Allow","Action":"ecr:GetAuthorizationToken","Resource":"*"},
 {"Effect":"Allow","Action":["ecr:BatchCheckLayerAvailability","ecr:InitiateLayerUpload","ecr:UploadLayerPart",
   "ecr:CompleteLayerUpload","ecr:PutImage","ecr:BatchGetImage","ecr:GetDownloadUrlForLayer"],
  "Resource":"arn:aws:ecr:${REGION}:${ACCOUNT}:repository/${NAME}"},
 {"Effect":"Allow","Action":["lambda:UpdateFunctionCode","lambda:GetFunction","lambda:GetFunctionConfiguration",
   "lambda:GetFunctionUrlConfig"],
  "Resource":"arn:aws:lambda:${REGION}:${ACCOUNT}:function:${NAME}"}]}
JSON
)
aws iam put-role-policy --role-name "$DEPLOY_ROLE" --policy-name deploy --policy-document "$POLICY"

echo "AWS_REGION=${REGION}"
echo "AWS_DEPLOY_ROLE=$(aws iam get-role --role-name "$DEPLOY_ROLE" --query Role.Arn --output text)"
echo "AWS_ECR_REPOSITORY=${REGISTRY}/${NAME}"
echo "LAMBDA_FUNCTION=${NAME}"
echo "URL=${URL}"
