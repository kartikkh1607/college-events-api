#!/usr/bin/env bash
# One-time: create the CI/CD pipeline stack. After this, every git push deploys
# to college-events-api-dev, and to college-events-api-prod after manual approval.
# Usage: ./scripts/deploy-pipeline.sh <github-owner/repo> <alert-email> [branch]
#   branch = the git branch the pipeline watches (default main). Use a feature branch
#            only to test a pull request end to end; re-run without it after merging.
set -euo pipefail

REPO="${1:?Usage: $0 <github-owner/repo> <alert-email> [branch]}"
EMAIL="${2:?Usage: $0 <github-owner/repo> <alert-email> [branch]}"
BRANCH="${3:-main}"
REGION="${AWS_REGION:-ap-south-1}"
APP_STACK="college-events-api"

aws cloudformation deploy \
  --region "$REGION" \
  --stack-name "${APP_STACK}-pipeline" \
  --template-file pipeline/pipeline.yaml \
  --capabilities CAPABILITY_IAM \
  --parameter-overrides GitHubRepo="$REPO" AlertEmail="$EMAIL" AppStackName="$APP_STACK" BranchName="$BRANCH" \
  --tags Project=college-events-api UseCase=UC06

aws cloudformation describe-stacks --region "$REGION" --stack-name "${APP_STACK}-pipeline" \
  --query "Stacks[0].Outputs" --output table

cat <<'MSG'

NEXT (one-time, cannot be done from code - AWS requires a human to authorise GitHub):
  1. Console > Developer Tools > Settings > Connections
  2. Open "college-events-api-gh" (status: Pending) > Update pending connection > authorise GitHub
  3. Console > CodePipeline > college-events-api-pipeline > Release change
  4. Confirm the SNS subscription emails (one from the dev stack, one from prod)
  5. After the dev deploy, approve the release in the pipeline's Approval stage
MSG
