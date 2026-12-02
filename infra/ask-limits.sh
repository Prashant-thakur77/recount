#!/usr/bin/env bash
# Caps how many Lambda execution environments can run Recount at once, and tells the app that cap,
# so Ask Recount's per-minute question limits hold across environments (api/routes/ask.py says
# exactly what they guarantee). Run by the maintainer before setting ANTHROPIC_API_KEY on the
# function; until it has run, POST /api/ask on Lambda answers 503 and never calls the model.
# Idempotent: rerun it to change the cap.
#
#   ./infra/ask-limits.sh                 (CAP=5: 6 questions a minute per environment, 1 per caller)
#   CAP=3 ./infra/ask-limits.sh
#
# The cap applies to the whole function, the calculator included: at most CAP requests run at
# once, and Lambda answers 429 to any more. CAP must be a whole number from 1 to 30.
#
# Reserving concurrency needs the account's Lambda concurrency quota to leave 10 unreserved; new
# accounts often have a quota of 10, where no reservation is possible. Then either request a
# quota increase, or run with CAP_FROM_ACCOUNT_LIMIT=1, which declares the account's own
# concurrency quota (if it is 30 or less) as the cap, since no more environments than that can run
# in the account at once. Rerun this script after any quota change.
#
# The hard ceiling on spend is not this script: set a spend limit on the workspace that owns the
# API key, in the Anthropic Console.
set -euo pipefail
REGION="${AWS_REGION:-us-east-1}"
NAME="${NAME:-recount}"
CAP="${CAP:-5}"
if ! [[ "$CAP" =~ ^[0-9]+$ ]] || (( CAP < 1 || CAP > 30 )); then
  echo "CAP must be a whole number from 1 to 30" >&2
  exit 1
fi

if [[ "${CAP_FROM_ACCOUNT_LIMIT:-0}" == "1" ]]; then
  INSTANCES=$(aws lambda get-account-settings --region "$REGION" \
    --query AccountLimit.ConcurrentExecutions --output text)
  if ! [[ "$INSTANCES" =~ ^[0-9]+$ ]] || (( INSTANCES < 1 || INSTANCES > 30 )); then
    echo "The account's concurrency quota ($INSTANCES) is not a usable cap (1 to 30)." >&2
    exit 1
  fi
else
  aws lambda put-function-concurrency --function-name "$NAME" --region "$REGION" \
    --reserved-concurrent-executions "$CAP" >/dev/null
  INSTANCES="$CAP"
fi

# update-function-configuration replaces the whole environment, so the existing variables (the
# API key among them) are read and written back with RECOUNT_MAX_INSTANCES added. They pass
# through a private temporary file and are never printed.
umask 077
TMP=$(mktemp)
trap 'rm -f "$TMP"' EXIT
aws lambda get-function-configuration --function-name "$NAME" --region "$REGION" \
  --query Environment.Variables --output json |
  python3 -c 'import json, sys
variables = json.load(sys.stdin) or {}
variables["RECOUNT_MAX_INSTANCES"] = sys.argv[1]
print(json.dumps({"Variables": variables}))' "$INSTANCES" >"$TMP"
aws lambda update-function-configuration --function-name "$NAME" --region "$REGION" \
  --environment "file://$TMP" >/dev/null
aws lambda wait function-updated-v2 --function-name "$NAME" --region "$REGION"
echo "RECOUNT_MAX_INSTANCES=${INSTANCES}"
