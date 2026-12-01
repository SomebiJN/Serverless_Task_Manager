#!/usr/bin/env bash
# One-time setup for remote Terraform state, then `terraform init`.
#
#   ./scripts/bootstrap_state.sh
#
# Creates (if missing) a private, versioned, encrypted S3 bucket named
# serverless-task-manager-tfstate-<account-id>, then initializes Terraform
# to store its state there. Safe to re-run.
# Uses your current AWS credentials (set AWS_PROFILE to choose a profile).
set -euo pipefail

REGION="${AWS_REGION:-us-east-2}"
ACCOUNT_ID=$(aws sts get-caller-identity --query Account --output text)
BUCKET="serverless-task-manager-tfstate-${ACCOUNT_ID}"

if aws s3api head-bucket --bucket "$BUCKET" 2>/dev/null; then
  echo "State bucket $BUCKET already exists."
else
  echo "Creating state bucket $BUCKET in $REGION..."
  if [[ "$REGION" == "us-east-1" ]]; then
    aws s3api create-bucket --bucket "$BUCKET" --region "$REGION" >/dev/null
  else
    aws s3api create-bucket --bucket "$BUCKET" --region "$REGION" \
      --create-bucket-configuration "LocationConstraint=$REGION" >/dev/null
  fi
fi

# Keep old state versions so a bad apply can be rolled back.
aws s3api put-bucket-versioning --bucket "$BUCKET" \
  --versioning-configuration Status=Enabled
aws s3api put-public-access-block --bucket "$BUCKET" \
  --public-access-block-configuration \
  BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true
aws s3api put-bucket-encryption --bucket "$BUCKET" \
  --server-side-encryption-configuration \
  '{"Rules":[{"ApplyServerSideEncryptionByDefault":{"SSEAlgorithm":"AES256"},"BucketKeyEnabled":true}]}'

cd "$(dirname "$0")/../infra"
terraform init -input=false -backend-config="bucket=${BUCKET}" "$@"
