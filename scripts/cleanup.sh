#!/usr/bin/env bash
# Deletes what this project created, then prints proof of what is left.
# Usage: ./scripts/cleanup.sh [STAGE]
#   dev  (default) - delete only the dev application stack
#   prod           - delete only the prod application stack
#   all            - delete dev + prod stacks, empty the artifact bucket, delete the pipeline,
#                    and delete the SAM CLI's managed stack (aws-sam-cli-managed-default)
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

# Deletes every object version and delete marker, so a versioned bucket can be deleted.
# (aws s3 rm --recursive only adds delete markers on a versioned bucket.)
empty_versioned_bucket() {
  local objs
  while :; do
    objs="$(aws s3api list-object-versions --bucket "$1" --region "$REGION" --max-items 1000 --output json       --query '{Objects: [Versions || `[]`, DeleteMarkers || `[]`][].{Key: Key, VersionId: VersionId}, Quiet: `true`}')"
    echo "$objs" | grep -q '"Key"' || break
    aws s3api delete-objects --bucket "$1" --region "$REGION" --delete "$objs" > /dev/null
  done
}

if [ "$STAGE" != "all" ]; then
  delete_stack "$APP-$STAGE"
  echo "Done. Only $APP-$STAGE was deleted; the other stage and the pipeline still exist."
  echo "Run '$0 all' to delete everything."
  exit 0
fi

echo "1/5 Deleting application stacks (dev and prod)..."
delete_stack "$APP-dev"
delete_stack "$APP-prod"

echo "2/5 Emptying artifact bucket..."
BUCKET="$(aws cloudformation describe-stacks --region "$REGION" --stack-name "$APP-pipeline" \
  --query "Stacks[0].Outputs[?OutputKey=='ArtifactBucketName'].OutputValue" --output text 2>/dev/null || true)"
if [ -n "$BUCKET" ] && [ "$BUCKET" != "None" ]; then
  aws s3 rm "s3://$BUCKET" --recursive --region "$REGION"
fi
# The release source bucket (artifact.zip from GitHub Actions) is versioned.
SOURCE_BUCKET="$(aws cloudformation describe-stacks --region "$REGION" --stack-name "$APP-pipeline" \
  --query "Stacks[0].Outputs[?OutputKey=='SourceBucketName'].OutputValue" --output text 2>/dev/null || true)"
if [ -n "$SOURCE_BUCKET" ] && [ "$SOURCE_BUCKET" != "None" ]; then
  empty_versioned_bucket "$SOURCE_BUCKET"
fi

echo "3/5 Deleting pipeline stack..."
delete_stack "$APP-pipeline"

# Created by "sam deploy --resolve-s3" (local test deploys). It is shared by every SAM
# project in this account and region, so it is only removed by "all".
echo "4/5 Deleting the SAM CLI managed stack (empties its versioned bucket first)..."
SAM_STACK="aws-sam-cli-managed-default"
SAM_BUCKET="$(aws cloudformation describe-stacks --region "$REGION" --stack-name "$SAM_STACK"   --query "Stacks[0].Outputs[?OutputKey=='SourceBucket'].OutputValue" --output text 2>/dev/null || true)"
if [ -n "$SAM_BUCKET" ] && [ "$SAM_BUCKET" != "None" ]; then
  empty_versioned_bucket "$SAM_BUCKET"
  delete_stack "$SAM_STACK"
else
  echo "   $SAM_STACK not found, skipping."
fi

echo "5/5 Evidence - resources still tagged Project=$APP"
echo "(should be empty, or only the secret / KMS keys that are 'pending deletion'):"
aws resourcegroupstaggingapi get-resources --region "$REGION" \
  --tag-filters Key=Project,Values="$APP" --query "ResourceTagMappingList[].ResourceARN" --output table
aws cloudformation list-stacks --region "$REGION" --stack-status-filter DELETE_COMPLETE \
  --query "StackSummaries[?starts_with(StackName,'$APP')].[StackName,StackStatus,DeletionTime]" --output table
echo "Done. $(date)"
