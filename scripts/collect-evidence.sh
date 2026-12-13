#!/usr/bin/env bash
# Saves CLI evidence for the evaluation into docs/evidence/ (see docs/evidence/README.md).
# Read-only: it only calls describe/list/get APIs. Run it again after each demo step
# (good release, rollback) to refresh the files.
# The AWS account ID is replaced with <account-id> in every file it writes, and it never
# reads the admin-token secret.
# Usage: ./scripts/collect-evidence.sh
set -uo pipefail

REGION="${AWS_REGION:-ap-south-1}"
APP="college-events-api"
OUT="docs/evidence"
mkdir -p "$OUT"
ACCOUNT="$(aws sts get-caller-identity --query Account --output text)"

# save FILE CMD...: run an AWS CLI command, redact the account ID, write the result.
save() {
  local file="$1"; shift
  if "$@" --region "$REGION" > "$OUT/$file.tmp" 2>&1; then :; else echo "  (command failed, output kept)"; fi
  sed "s/$ACCOUNT/<account-id>/g" "$OUT/$file.tmp" > "$OUT/$file" && rm -f "$OUT/$file.tmp"
  echo "  wrote $OUT/$file"
}

echo "Pipeline runs"
save pipeline-executions.txt aws codepipeline list-pipeline-executions --pipeline-name "$APP-pipeline" \
  --max-items 20 --output table \
  --query "pipelineExecutionSummaries[].{Started:startTime,Status:status,Commit:sourceRevisions[0].revisionId,Id:pipelineExecutionId}"
save pipeline-state.txt aws codepipeline get-pipeline-state --name "$APP-pipeline" --output table \
  --query "stageStates[].{Stage:stageName,Status:latestExecution.status,Error:actionStates[0].latestExecution.errorDetails.message}"

for STAGE in dev prod; do
  STACK="$APP-$STAGE"
  if ! aws cloudformation describe-stacks --region "$REGION" --stack-name "$STACK" > /dev/null 2>&1; then
    echo "$STACK: not deployed, skipped"; continue
  fi
  echo "$STACK"
  save "stack-$STAGE.txt" aws cloudformation describe-stacks --stack-name "$STACK" --output table \
    --query "Stacks[0].{Status:StackStatus,Updated:LastUpdatedTime,Created:CreationTime,Outputs:Outputs[?OutputKey!='AdminTokenSecretArn']}"

  # CodeDeploy: the latest deployment of each deployment group (read and write functions).
  CD_APP="$(aws cloudformation describe-stack-resource --region "$REGION" --stack-name "$STACK" \
    --logical-resource-id ServerlessDeploymentApplication --query StackResourceDetail.PhysicalResourceId --output text)"
  for DG in $(aws deploy list-deployment-groups --region "$REGION" --application-name "$CD_APP" \
                --query "deploymentGroups" --output text); do
    LATEST="$(aws deploy list-deployments --region "$REGION" --application-name "$CD_APP" \
      --deployment-group-name "$DG" --query "deployments[0]" --output text)"
    SHORT="$(echo "$DG" | sed -E 's/.*(Read|Write).*/\1/' | tr 'A-Z' 'a-z')"
    if [ "$LATEST" = "None" ] || [ -z "$LATEST" ]; then
      echo "  $DG: no CodeDeploy deployment yet (the first create of a stack does not run one)"; continue
    fi
    save "codedeploy-latest-$STAGE-$SHORT.json" aws deploy get-deployment --deployment-id "$LATEST" --output json
  done

  # Alarm history: shows the new-version error alarm going to ALARM during a rollback.
  ALARMS="$(aws cloudformation describe-stack-resources --region "$REGION" --stack-name "$STACK" \
    --query "StackResources[?ResourceType=='AWS::CloudWatch::Alarm'].PhysicalResourceId" --output text)"
  for A in $ALARMS; do
    case "$A" in *NewVersion*) ;; *) continue ;; esac
    SHORT="$(echo "$A" | sed -E 's/.*(Read|Write)NewVersion.*/\1/' | tr 'A-Z' 'a-z')"
    save "alarm-history-$STAGE-$SHORT.json" aws cloudwatch describe-alarm-history --alarm-name "$A" \
      --history-item-type StateUpdate --max-records 20 --output json
  done
done

echo "Tags"
save tagged-resources.txt aws resourcegroupstaggingapi get-resources \
  --tag-filters "Key=Project,Values=$APP" --output table \
  --query "ResourceTagMappingList[].{Resource:ResourceARN,Environment:Tags[?Key=='Environment']|[0].Value,UseCase:Tags[?Key=='UseCase']|[0].Value}"

echo "Done. Check the files before committing: no token, account ID shown as <account-id>."
