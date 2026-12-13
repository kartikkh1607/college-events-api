#!/usr/bin/env bash
# Quick end-to-end check of a deployed API: health, auth, create, list, get,
# update, delete, and get-after-delete (404).
# Usage: ./scripts/smoke.sh [STAGE]   STAGE = dev (default) | prod
set -euo pipefail

STAGE="${1:-dev}"
case "$STAGE" in dev|prod) ;; *) echo "STAGE must be dev or prod (got '$STAGE')" >&2; exit 2 ;; esac

REGION="${AWS_REGION:-ap-south-1}"
STACK="college-events-api-$STAGE"

out() { aws cloudformation describe-stacks --region "$REGION" --stack-name "$STACK" \
          --query "Stacks[0].Outputs[?OutputKey=='$1'].OutputValue" --output text; }

API="$(out ApiUrl)"
TOKEN="$(aws secretsmanager get-secret-value --region "$REGION" \
          --secret-id "$(out AdminTokenSecretArn)" --query SecretString --output text)"

echo "Stage: $STAGE   API: $API"
echo "--- GET /health";        curl -s "$API/health"; echo
echo "--- POST without token (expect 401)"
curl -s -o /dev/null -w "%{http_code}\n" -X POST "$API/events" -H "Content-Type: application/json" -d '{}'
echo "--- POST /events"
CREATED="$(curl -s -X POST "$API/events" -H "Content-Type: application/json" -H "x-admin-token: $TOKEN" \
  -d '{"title":"Tech Fest Hackathon","date":"2027-02-14","venue":"Main Auditorium","capacity":300}')"
echo "$CREATED"
ID="$(echo "$CREATED" | python3 -c 'import json,sys; print(json.load(sys.stdin)["id"])')"
echo "--- GET /events";        curl -s "$API/events"; echo
echo "--- GET /events/$ID";    curl -s "$API/events/$ID"; echo
echo "--- PUT /events/$ID"
curl -s -X PUT "$API/events/$ID" -H "Content-Type: application/json" -H "x-admin-token: $TOKEN" \
  -d '{"title":"Tech Fest Hackathon Finals","date":"2027-02-15","venue":"Open Air Theatre","capacity":350}'; echo
echo "--- DELETE /events/$ID (expect 204)"
curl -s -o /dev/null -w "%{http_code}\n" -X DELETE "$API/events/$ID" -H "x-admin-token: $TOKEN"
echo "--- GET /events/$ID after delete (expect 404)"
curl -s -o /dev/null -w "%{http_code}\n" "$API/events/$ID"
