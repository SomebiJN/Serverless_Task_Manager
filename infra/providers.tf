terraform {
  # 1.10+ for S3-native state locking (use_lockfile).
  required_version = ">= 1.10.0"

  # State lives in S3 so it survives the machine that ran Terraform.
  # The bucket name includes the AWS account ID, so it's passed at init time:
  #   terraform init -backend-config="bucket=<bucket>"
  # scripts/bootstrap_state.sh creates the bucket and runs that for you.
  backend "s3" {
    key          = "serverless-task-manager/terraform.tfstate"
    region       = "us-east-2"
    encrypt      = true
    use_lockfile = true
  }

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "5.85.0"
    }
    archive = {
      source  = "hashicorp/archive"
      version = "~> 2.7"
    }
  }
}

provider "aws" {
  region = var.aws_region
}
