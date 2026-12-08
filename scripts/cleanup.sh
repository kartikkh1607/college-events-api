#!/usr/bin/env bash
# Deletes what this project created, then prints proof of what is left.
# Usage: ./scripts/cleanup.sh [STAGE]
#   dev  (default) - delete only the dev application stack
#   prod           - delete only the prod application stack
#   all            - delete dev + prod stacks, empty the artifact bucket, delete the pipeline
# After the final demo run "./scripts/cleanup.sh all" and screenshot the output as evidence.
set -euo pipefail

STAGE="${1:-dev}"
case "$STAGE" in dev|prod|all) ;; *) echo "STAGE must be dev, prod or all (got '$STAGE')" >&2; exit 2 ;; esac

REGION="${AWS_REGION:-ap-south-1}"
APP="college-events-api"

delete_stack() {
  echo "Deleting stack $1..."
  aws cloudformation delete-stack --region "$REGION" --stack-name "$1"
  aws cloudformation wait stack-delete-complete --region "$REGION" --stack-name "$1"
}

if [ "$STAGE" != "all" ]; then
  delete_stack "$APP-$STAGE"
  echo "Done. Only $APP-$STAGE was deleted; the other stage and the pipeline still exist."
  echo "Run '$0 all' to delete everything."
  exit 0
fi

echo "1/4 Deleting application stacks (dev and prod)..."
delete_stack "$APP-dev"
delete_stack "$APP-prod"

echo "2/4 Emptying artifact bucket..."
BUCKET="$(aws cloudformation describe-stacks --region "$REGION" --stack-name "$APP-pipeline" \
  --query "Stacks[0].Outputs[?OutputKey=='ArtifactBucketName'].OutputValue" --output text 2>/dev/null || true)"
if [ -n "$BUCKET" ] && [ "$BUCKET" != "None" ]; then
  aws s3 rm "s3://$BUCKET" --recursive --region "$REGION"
fi

echo "3/4 Deleting pipeline stack..."
delete_stack "$APP-pipeline"

echo "4/4 Evidence - resources still tagged Project=$APP"
echo "(should be empty, or only the secret / KMS keys that are 'pending deletion'):"
aws resourcegroupstaggingapi get-resources --region "$REGION" \
  --tag-filters Key=Project,Values="$APP" --query "ResourceTagMappingList[].ResourceARN" --output table
aws cloudformation list-stacks --region "$REGION" --stack-status-filter DELETE_COMPLETE \
  --query "StackSummaries[?starts_with(StackName,'$APP')].[StackName,StackStatus,DeletionTime]" --output table
echo "Done. $(date)"
