#!/usr/bin/env bash
# Sends steady traffic so the canary (10% of requests) actually gets hit.
# Run this in a second terminal while the pipeline is deploying.
# Usage: ./scripts/traffic.sh [seconds]   (default 600 = 10 minutes)
set -uo pipefail

REGION="${AWS_REGION:-ap-south-1}"
DURATION="${1:-600}"
API="$(aws cloudformation describe-stacks --region "$REGION" --stack-name college-events-api \
        --query "Stacks[0].Outputs[?OutputKey=='ApiUrl'].OutputValue" --output text)"

end=$((SECONDS + DURATION)); ok=0; bad=0
echo "Sending traffic to $API/events for ${DURATION}s (Ctrl+C to stop)"
while [ $SECONDS -lt $end ]; do
  code="$(curl -s -o /dev/null -w '%{http_code}' "$API/events")"
  if [ "$code" = "200" ]; then ok=$((ok+1)); else bad=$((bad+1)); fi
  printf "\r200 OK: %-6s errors: %-6s last: %s   " "$ok" "$bad" "$code"
  sleep 0.3
done
echo
