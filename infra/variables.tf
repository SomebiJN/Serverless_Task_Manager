# Input variable definitions

variable "aws_region" {
  description = "AWS Region for all resources. Must be your AWS project's Region."
  type        = string
  default     = "us-east-2"
}

variable "project_name" {
  description = "Prefix used to name the Cognito resources."
  type        = string
  default     = "task-manager"
}
