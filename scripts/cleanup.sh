#!/usr/bin/env bash
# Deletes EVERYTHING this project created, then prints proof that nothing is left.
# Save the output (screenshot) as clean-up evidence for the evaluation.
set -euo pipefail

REGION="${AWS_REGION:-ap-south-1}"
APP="college-events-api"

echo "1/4 Deleting application stack..."
aws cloudformation delete-stack --region "$REGION" --stack-name "$APP"
aws cloudformation wait stack-delete-complete --region "$REGION" --stack-name "$APP"

echo "2/4 Emptying artifact bucket..."
BUCKET="$(aws cloudformation describe-stacks --region "$REGION" --stack-name "$APP-pipeline" \
  --query "Stacks[0].Outputs[?OutputKey=='ArtifactBucketName'].OutputValue" --output text 2>/dev/null || true)"
if [ -n "$BUCKET" ] && [ "$BUCKET" != "None" ]; then
  aws s3 rm "s3://$BUCKET" --recursive --region "$REGION"
fi

echo "3/4 Deleting pipeline stack..."
aws cloudformation delete-stack --region "$REGION" --stack-name "$APP-pipeline"
aws cloudformation wait stack-delete-complete --region "$REGION" --stack-name "$APP-pipeline"

echo "4/4 Evidence - resources still tagged Project=$APP (should be empty or only 'pending deletion' secret):"
aws resourcegroupstaggingapi get-resources --region "$REGION" \
  --tag-filters Key=Project,Values="$APP" --query "ResourceTagMappingList[].ResourceARN" --output table
aws cloudformation list-stacks --region "$REGION" --stack-status-filter DELETE_COMPLETE \
  --query "StackSummaries[?starts_with(StackName,'$APP')].[StackName,StackStatus,DeletionTime]" --output table
echo "Done. $(date)"
