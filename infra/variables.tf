# Input variable definitions

variable "aws_region" {
  description = "AWS region for all resources."
  type        = string
  default     = "us-west-2"
}

variable "project_name" {
  description = "Prefix used to name the Cognito resources."
  type        = string
  default     = "task-manager"
}
