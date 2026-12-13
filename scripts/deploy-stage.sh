#!/usr/bin/env bash
# Deploys one stage from this machine with exactly the pipeline's steps, for when CodeBuild
# cannot run (the account's CodeBuild build quota is 0, README section 7 "Known limitations"):
#   1. the Build stage's gate: cfn-lint, bandit, checkov, pytest   (any failure stops here)
#   2. sam build + sam package into the pipeline's artifact bucket (sam/<commit>/)
#   3. aws cloudformation deploy AS THE PIPELINE'S CloudFormationDeployRole, with the same
#      parameters as the Deploy-Dev / Deploy-Prod actions
# Updating an existing stack runs the CodeDeploy canary (10% for 5 minutes, alarm rollback)
# exactly as a pipeline run would. A failed canary makes this script exit non-zero.
# Usage: ./scripts/deploy-stage.sh <dev|prod>
# Needs on PATH: aws, sam, cfn-lint, bandit, checkov, python (pip install -r requirements-dev.txt
# aws-sam-cli "checkov==3.2.459" in a virtualenv).
set -euo pipefail

STAGE="${1:?Usage: $0 <dev|prod>}"
case "$STAGE" in dev|prod) ;; *) echo "STAGE must be dev or prod (got '$STAGE')" >&2; exit 2 ;; esac
REGION="${AWS_REGION:-ap-south-1}"
APP="college-events-api"
export AWS_REGION="$REGION" BC_SKIP_MAPPING=TRUE

if [ -n "$(git status --porcelain -- src template.yaml)" ]; then
  echo "src/ or template.yaml has uncommitted changes. Commit first so the package matches a commit." >&2
  exit 1
fi
COMMIT="$(git rev-parse HEAD)"

echo "== Gate (same as buildspec.yml)"
cfn-lint template.yaml pipeline/pipeline.yaml
bandit -q -r src
checkov -f template.yaml -f pipeline/pipeline.yaml --framework cloudformation --compact --quiet
python -m pytest -q

pipeline_out() { aws cloudformation describe-stacks --stack-name "$APP-pipeline" \
                   --query "Stacks[0].$1" --output text; }
BUCKET="$(pipeline_out "Outputs[?OutputKey=='ArtifactBucketName'].OutputValue")"
EMAIL="$(pipeline_out "Parameters[?ParameterKey=='AlertEmail'].ParameterValue")"
ROLE="$(aws cloudformation describe-stack-resource --stack-name "$APP-pipeline" \
          --logical-resource-id CloudFormationDeployRole --query StackResourceDetail.PhysicalResourceId --output text)"
ROLE_ARN="$(aws iam get-role --role-name "$ROLE" --query Role.Arn --output text)"

echo "== Build and package commit $COMMIT"
sam build
sam package --s3-bucket "$BUCKET" --s3-prefix "sam/$COMMIT" --output-template-file packaged.yaml

echo "== Deploy $APP-$STAGE as the pipeline's deploy role"
aws cloudformation deploy \
  --stack-name "$APP-$STAGE" \
  --template-file packaged.yaml \
  --role-arn "$ROLE_ARN" \
  --capabilities CAPABILITY_IAM CAPABILITY_AUTO_EXPAND \
  --parameter-overrides "AlertEmail=$EMAIL" "Environment=$STAGE" "DeployRoleArn=$ROLE_ARN" \
  --no-fail-on-empty-changeset

aws cloudformation describe-stacks --stack-name "$APP-$STAGE" \
  --query "Stacks[0].[StackStatus, Outputs[?OutputKey=='ApiUrl'].OutputValue | [0]]" --output text
