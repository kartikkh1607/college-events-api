#!/usr/bin/env bash
# Creates or updates the CI/CD pipeline stack. After this, every push to the branch runs
# GitHub Actions (gate + sam package), which uploads artifact.zip to the S3 source bucket;
# that starts CodePipeline: college-events-api-dev, manual approval, college-events-api-prod.
# Usage: ./scripts/deploy-pipeline.sh <github-owner/repo> <alert-email> [branch]
#   branch = the only branch allowed to publish releases (default main).
# Needs: aws, and gh (logged in) to look up the repository's numeric IDs for the OIDC trust policy.
set -euo pipefail

REPO="${1:?Usage: $0 <github-owner/repo> <alert-email> [branch]}"
EMAIL="${2:?Usage: $0 <github-owner/repo> <alert-email> [branch]}"
BRANCH="${3:-main}"
REGION="${AWS_REGION:-ap-south-1}"
APP_STACK="college-events-api"

# GitHub's immutable OIDC subject contains the owner ID and repository ID.
OWNER_ID="$(gh api "repos/$REPO" --jq .owner.id)"
REPO_ID="$(gh api "repos/$REPO" --jq .id)"

aws cloudformation deploy \
  --region "$REGION" \
  --stack-name "${APP_STACK}-pipeline" \
  --template-file pipeline/pipeline.yaml \
  --capabilities CAPABILITY_IAM \
  --parameter-overrides GitHubRepo="$REPO" AlertEmail="$EMAIL" AppStackName="$APP_STACK" \
      BranchName="$BRANCH" GitHubOwnerId="$OWNER_ID" GitHubRepositoryId="$REPO_ID" \
  --tags Project=college-events-api UseCase=UC06

out() { aws cloudformation describe-stacks --region "$REGION" --stack-name "${APP_STACK}-pipeline" \
          --query "Stacks[0].Outputs[?OutputKey=='$1'].OutputValue" --output text; }

# The workflow reads these as repository variables (not secrets: no credentials involved).
gh variable set AWS_ROLE_ARN    --repo "$REPO" --body "$(out GitHubActionsRoleArn)"
gh variable set SOURCE_BUCKET   --repo "$REPO" --body "$(out SourceBucketName)"
gh variable set ARTIFACT_BUCKET --repo "$REPO" --body "$(out ArtifactBucketName)"
echo "GitHub repository variables AWS_ROLE_ARN, SOURCE_BUCKET, ARTIFACT_BUCKET set from the stack outputs."

cat <<'MSG'

NEXT:
  1. Push to the branch (or merge a pull request): GitHub Actions runs the gate, packages,
     and uploads artifact.zip; EventBridge starts CodePipeline.
  2. Confirm the SNS subscription emails (one from the dev stack, one from prod).
  3. After the dev canary, approve the release in the pipeline's Approval stage.
MSG
