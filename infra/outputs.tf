# Output value definitions

output "api_gateway_url" {
  description = "Base URL of the deployed API (prod stage)."
  value       = aws_api_gateway_stage.prod.invoke_url
}

output "aws_region" {
  value = var.aws_region
}

output "cognito_user_pool_id" {
  value = aws_cognito_user_pool.users.id
}

output "cognito_client_id" {
  description = "App client ID used to sign up and sign in."
  value       = aws_cognito_user_pool_client.api.id
}
