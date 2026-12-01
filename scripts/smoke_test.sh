#!/usr/bin/env bash
# End-to-end check of a deployed stack. Run after `terraform apply`:
#
#   ./scripts/smoke_test.sh
#
# Creates two throwaway Cognito users, exercises every endpoint, checks that
# one user can't see or change the other's tasks, then deletes the users.
# Needs: AWS CLI with admin access to the user pool, curl, python3.
set -euo pipefail

cd "$(dirname "$0")/../infra"
API_URL=$(terraform output -raw api_gateway_url)
CLIENT_ID=$(terraform output -raw cognito_client_id)
USER_POOL_ID=$(terraform output -raw cognito_user_pool_id)
export AWS_REGION=$(terraform output -raw aws_region)

RUN_ID=$(date +%s)
PASSWORD="Smoke-${RUN_ID}-Aa1"
USER_A="smoke-a-${RUN_ID}@example.com"
USER_B="smoke-b-${RUN_ID}@example.com"
FAILURES=0

cleanup() {
  for u in "$USER_A" "$USER_B"; do
    aws cognito-idp admin-delete-user --user-pool-id "$USER_POOL_ID" --username "$u" 2>/dev/null || true
  done
}
trap cleanup EXIT

make_user() {
  aws cognito-idp admin-create-user --user-pool-id "$USER_POOL_ID" --username "$1" \
    --message-action SUPPRESS >/dev/null
  aws cognito-idp admin-set-user-password --user-pool-id "$USER_POOL_ID" --username "$1" \
    --password "$PASSWORD" --permanent
  aws cognito-idp initiate-auth --client-id "$CLIENT_ID" --auth-flow USER_PASSWORD_AUTH \
    --auth-parameters "USERNAME=$1,PASSWORD=$PASSWORD" \
    --query 'AuthenticationResult.IdToken' --output text
}

# request METHOD PATH TOKEN [BODY] -> prints "<status> <body>"
request() {
  local args=(-s -o /tmp/smoke_body -w '%{http_code}' -X "$1" "$API_URL$2")
  [[ -n "$3" ]] && args+=(-H "Authorization: $3")
  [[ -n "${4:-}" ]] && args+=(-H "Content-Type: application/json" -d "$4")
  local status
  status=$(curl "${args[@]}")
  echo "$status $(cat /tmp/smoke_body)"
}

expect() {
  local name=$1 want=$2 got=${3%% *}
  if [[ "$got" == "$want" ]]; then
    echo "PASS  $name ($got)"
  else
    echo "FAIL  $name: expected $want, got $3"
    FAILURES=$((FAILURES + 1))
  fi
}

echo "Testing $API_URL"
TOKEN_A=$(make_user "$USER_A")
TOKEN_B=$(make_user "$USER_B")

expect "no token -> 401" 401 "$(request GET /tasks "")"
expect "bad token -> 401" 401 "$(request GET /tasks "not-a-token")"

RES=$(request POST /tasks "$TOKEN_A" '{"title": "smoke test", "priority": "high"}')
expect "create" 201 "$RES"
TASK_ID=$(python3 -c 'import json,sys; print(json.loads(sys.argv[1].split(" ",1)[1])["task"]["task_id"])' "$RES")

expect "get own task" 200 "$(request GET "/tasks/$TASK_ID" "$TOKEN_A")"
RES=$(request GET /tasks "$TOKEN_A")
expect "list own tasks" 200 "$RES"
[[ "$RES" == *"$TASK_ID"* ]] || { echo "FAIL  list does not include the new task"; FAILURES=$((FAILURES + 1)); }
expect "update own task" 200 "$(request PUT "/tasks/$TASK_ID" "$TOKEN_A" '{"status": "done"}')"

expect "other user get -> 404" 404 "$(request GET "/tasks/$TASK_ID" "$TOKEN_B")"
expect "other user update -> 404" 404 "$(request PUT "/tasks/$TASK_ID" "$TOKEN_B" '{"title": "x"}')"
expect "other user delete -> 404" 404 "$(request DELETE "/tasks/$TASK_ID" "$TOKEN_B")"
RES=$(request GET /tasks "$TOKEN_B")
expect "other user list" 200 "$RES"
[[ "$RES" != *"$TASK_ID"* ]] || { echo "FAIL  other user's list includes the task"; FAILURES=$((FAILURES + 1)); }

expect "delete own task" 200 "$(request DELETE "/tasks/$TASK_ID" "$TOKEN_A")"
expect "get after delete -> 404" 404 "$(request GET "/tasks/$TASK_ID" "$TOKEN_A")"

echo
if [[ $FAILURES -eq 0 ]]; then echo "All checks passed."; else echo "$FAILURES check(s) failed."; exit 1; fi
