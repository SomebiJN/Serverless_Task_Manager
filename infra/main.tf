resource "aws_dynamodb_table" "tasks" {
  name         = "tasks-table"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "task_id"

  attribute {
    name = "task_id"
    type = "S"
  }

  attribute {
    name = "user_id"
    type = "S"
  }

  attribute {
    name = "created_at"
    type = "S"
  }

  attribute {
    name = "status"
    type = "S"
  }

  attribute {
    name = "due_date"
    type = "S"
  }

  # Lists one user's tasks, newest first (GET /tasks). Partitioning by
  # user_id means a query can only ever return that user's tasks.
  global_secondary_index {
    name            = "user-tasks-index"
    hash_key        = "user_id"
    range_key       = "created_at"
    projection_type = "ALL"
  }

  # Option to filter tasks by status and due date

  global_secondary_index {
    name            = "status-index"
    hash_key        = "status"
    projection_type = "ALL"
  }

  global_secondary_index {
    name            = "due-date-index"
    hash_key        = "due_date"
    projection_type = "ALL"
  }
}

# ---------------------------------------------
# Lambda functions (create, get, update, delete)
# ---------------------------------------------

locals {
  # Each function and the API route that invokes it.
  #   resource = "tasks" -> /tasks, "task" -> /tasks/{task_id}
  functions = {
    create_task = { method = "POST", resource = "tasks" }
    list_tasks  = { method = "GET", resource = "tasks" }
    get_task    = { method = "GET", resource = "task" }
    update_task = { method = "PUT", resource = "task" }
    delete_task = { method = "DELETE", resource = "task" }
  }

  # Path pattern used to scope each function's invoke permission.
  api_resource_paths = {
    tasks = "tasks"
    task  = "tasks/*"
  }

  api_resource_ids = {
    tasks = aws_api_gateway_resource.tasks.id
    task  = aws_api_gateway_resource.task.id
  }
}

# All handlers share one package containing every .py file in src/ (including common.py).
data "archive_file" "lambda" {
  type        = "zip"
  output_path = "${path.module}/build/lambda.zip"

  dynamic "source" {
    for_each = fileset("${path.module}/../src", "*.py")
    content {
      content  = file("${path.module}/../src/${source.value}")
      filename = source.value
    }
  }
}

resource "aws_lambda_function" "task" {
  for_each = local.functions

  function_name    = each.key
  role             = aws_iam_role.lambda_exec.arn
  handler          = "${each.key}.lambda_handler"
  runtime          = "python3.12"
  filename         = data.archive_file.lambda.output_path
  source_code_hash = data.archive_file.lambda.output_base64sha256
  timeout          = 10

  environment {
    variables = {
      TABLE_NAME = aws_dynamodb_table.tasks.name
    }
  }

  depends_on = [aws_cloudwatch_log_group.lambda]
}

resource "aws_iam_role" "lambda_exec" {
  name = "serverless_lambda"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Action = "sts:AssumeRole"
      Effect = "Allow"
      Principal = {
        Service = "lambda.amazonaws.com"
      }
    }]
  })
}

# Least-privilege DynamoDB access: only the actions the handlers use.
#   create/get/update/delete -> item actions on the table
#   list                     -> Query on the user index only
resource "aws_iam_policy" "lambda_dynamodb_policy" {
  name = "lambda_dynamodb_policy"

  policy = jsonencode({
    Version = "2012-10-17",
    Statement = [
      {
        Sid    = "TaskItemAccess",
        Effect = "Allow",
        Action = [
          "dynamodb:PutItem",
          "dynamodb:GetItem",
          "dynamodb:UpdateItem",
          "dynamodb:DeleteItem"
        ],
        Resource = aws_dynamodb_table.tasks.arn
      },
      {
        Sid      = "ListOwnTasks",
        Effect   = "Allow",
        Action   = "dynamodb:Query",
        Resource = "${aws_dynamodb_table.tasks.arn}/index/user-tasks-index"
      }
    ]
  })
}

resource "aws_iam_role_policy_attachment" "lambda_dynamodb_attach" {
  role       = aws_iam_role.lambda_exec.name
  policy_arn = aws_iam_policy.lambda_dynamodb_policy.arn
}

# Log groups are created by Terraform (with a retention period), so the
# functions only need to write to their own groups, not create new ones.
resource "aws_cloudwatch_log_group" "lambda" {
  for_each = local.functions

  name              = "/aws/lambda/${each.key}"
  retention_in_days = 14
}

resource "aws_iam_role_policy" "lambda_logs" {
  name = "lambda_logs"
  role = aws_iam_role.lambda_exec.id

  policy = jsonencode({
    Version = "2012-10-17",
    Statement = [
      {
        Sid      = "WriteOwnLogs",
        Effect   = "Allow",
        Action   = ["logs:CreateLogStream", "logs:PutLogEvents"],
        Resource = [for g in aws_cloudwatch_log_group.lambda : "${g.arn}:*"]
      }
    ]
  })
}

# ---------------------------------------------
# API Gateway for task management
# ---------------------------------------------

resource "aws_api_gateway_rest_api" "task_api" {
  name        = "TaskAPI"
  description = "API for managing tasks"
}

# /tasks
resource "aws_api_gateway_resource" "tasks" {
  rest_api_id = aws_api_gateway_rest_api.task_api.id
  parent_id   = aws_api_gateway_rest_api.task_api.root_resource_id
  path_part   = "tasks"
}

# /tasks/{task_id}
resource "aws_api_gateway_resource" "task" {
  rest_api_id = aws_api_gateway_rest_api.task_api.id
  parent_id   = aws_api_gateway_resource.tasks.id
  path_part   = "{task_id}"
}

# Validates the Cognito ID token sent in the Authorization header.
resource "aws_api_gateway_authorizer" "cognito" {
  name            = "cognito"
  rest_api_id     = aws_api_gateway_rest_api.task_api.id
  type            = "COGNITO_USER_POOLS"
  provider_arns   = [aws_cognito_user_pool.users.arn]
  identity_source = "method.request.header.Authorization"
}

# Every route requires a valid token.
resource "aws_api_gateway_method" "task" {
  for_each = local.functions

  rest_api_id   = aws_api_gateway_rest_api.task_api.id
  resource_id   = local.api_resource_ids[each.value.resource]
  http_method   = each.value.method
  authorization = "COGNITO_USER_POOLS"
  authorizer_id = aws_api_gateway_authorizer.cognito.id
}

resource "aws_api_gateway_integration" "task" {
  for_each = local.functions

  rest_api_id             = aws_api_gateway_rest_api.task_api.id
  resource_id             = aws_api_gateway_method.task[each.key].resource_id
  http_method             = aws_api_gateway_method.task[each.key].http_method
  integration_http_method = "POST"
  type                    = "AWS_PROXY"
  uri                     = aws_lambda_function.task[each.key].invoke_arn
}

resource "aws_lambda_permission" "apigw" {
  for_each = local.functions

  statement_id  = "AllowAPIGatewayInvoke"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.task[each.key].function_name
  principal     = "apigateway.amazonaws.com"
  # Only this function's route (any stage) can invoke it.
  source_arn = "${aws_api_gateway_rest_api.task_api.execution_arn}/*/${each.value.method}/${local.api_resource_paths[each.value.resource]}"
}

resource "aws_api_gateway_deployment" "task_api_deployment" {
  rest_api_id = aws_api_gateway_rest_api.task_api.id

  # Redeploy whenever routes, auth or integrations change. Only stable inputs
  # are hashed (this file's config and resource IDs): hashing whole resource
  # objects includes computed attributes that can read back differently after
  # creation, which makes every plan want a redeploy.
  triggers = {
    redeployment = sha1(jsonencode([
      filesha1("${path.module}/main.tf"),
      aws_api_gateway_resource.tasks.id,
      aws_api_gateway_resource.task.id,
      aws_api_gateway_authorizer.cognito.id,
      aws_api_gateway_authorizer.cognito.provider_arns,
      [for m in aws_api_gateway_method.task : m.id],
      [for i in aws_api_gateway_integration.task : i.id],
    ]))
  }

  lifecycle {
    create_before_destroy = true
  }
}

resource "aws_api_gateway_stage" "prod" {
  deployment_id = aws_api_gateway_deployment.task_api_deployment.id
  rest_api_id   = aws_api_gateway_rest_api.task_api.id
  stage_name    = "prod"
}
