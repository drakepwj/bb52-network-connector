# Router and authorizer functions, their IAM roles and log groups.

data "aws_caller_identity" "current" {}
data "aws_region" "current" {}

locals {
  function_name   = "bb52-network-connector-websocket-${var.environment}"
  authorizer_name = "bb52-network-connector-authorizer-${var.environment}"
  package_path = "${path.root}/../build/function.zip"

  # Scoped to the account and region; referencing the API here would create a module cycle.
  execute_api_scope = "arn:aws:execute-api:${data.aws_region.current.region}:${data.aws_caller_identity.current.account_id}:*"
}

resource "aws_lambda_function" "websocket_handler" {
  function_name = local.function_name
  role          = aws_iam_role.lambda_role.arn
  handler  = "router.lambda_handler"
  runtime  = "python3.12"
  filename = local.package_path
  source_code_hash = filebase64sha256(local.package_path)

  environment {
    variables = {
      TABLE_NAME = var.table_name
    }
  }

  depends_on = [aws_cloudwatch_log_group.lambda]
}

resource "aws_lambda_function" "authorizer" {
  function_name = local.authorizer_name
  role          = aws_iam_role.authorizer_role.arn
  handler       = "ws_authorizer.lambda_handler"
  runtime       = "python3.12"
  filename         = local.package_path
  source_code_hash = filebase64sha256(local.package_path)

  environment {
    variables = {
      DEMO_KEY = var.demo_key
    }
  }

  depends_on = [aws_cloudwatch_log_group.authorizer]
}

resource "aws_cloudwatch_log_group" "authorizer" {
  name              = "/aws/lambda/${local.authorizer_name}"
  retention_in_days = var.log_retention_days
}

resource "aws_iam_role" "authorizer_role" {
  name = "bb52-network-connector-authorizer-role-${var.environment}"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Action    = "sts:AssumeRole"
        Effect    = "Allow"
        Principal = { Service = "lambda.amazonaws.com" }
      }
    ]
  })
}

resource "aws_iam_role_policy" "authorizer_policy" {
  name = "bb52-network-connector-authorizer-policy-${var.environment}"
  role = aws_iam_role.authorizer_role.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid      = "WriteOwnLogs"
        Effect   = "Allow"
        Action   = ["logs:CreateLogStream", "logs:PutLogEvents"]
        Resource = "${aws_cloudwatch_log_group.authorizer.arn}:*"
      },
    ]
  })
}

resource "aws_cloudwatch_log_group" "lambda" {
  name              = "/aws/lambda/${local.function_name}"
  retention_in_days = var.log_retention_days
}

resource "aws_iam_role" "lambda_role" {
  name = "bb52-network-connector-lambda-role-${var.environment}"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Action = "sts:AssumeRole"
        Effect = "Allow"
        Principal = {
          Service = "lambda.amazonaws.com"
        }
      }
    ]
  })
}

resource "aws_iam_role_policy" "lambda_policy" {
  name = "bb52-network-connector-lambda-policy-${var.environment}"
  role = aws_iam_role.lambda_role.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid    = "SessionTableAccess"
        Effect = "Allow"
        Action = [
          "dynamodb:PutItem",
          "dynamodb:GetItem",
          "dynamodb:Query",
          "dynamodb:UpdateItem",
          "dynamodb:DeleteItem",
        ]
        Resource = [
          var.table_arn,
          var.table_gsi_arn,
        ]
      },
      {
        # Posting to connections required execute-api:Invoke in addition to ManageConnections.
        Sid    = "ManageWebSocketConnections"
        Effect = "Allow"
        Action = [
          "execute-api:ManageConnections",
          "execute-api:Invoke",
        ]
        Resource = local.execute_api_scope
      },
      {
        Sid    = "WriteOwnLogs"
        Effect = "Allow"
        Action = [
          "logs:CreateLogStream",
          "logs:PutLogEvents",
        ]
        Resource = "${aws_cloudwatch_log_group.lambda.arn}:*"
      },
    ]
  })
}

output "function_name" {
  value = aws_lambda_function.websocket_handler.function_name
}

output "function_arn" {
  value = aws_lambda_function.websocket_handler.arn
}

output "function_invoke_arn" {
  value = aws_lambda_function.websocket_handler.invoke_arn
}

output "authorizer_invoke_arn" {
  value = aws_lambda_function.authorizer.invoke_arn
}

output "authorizer_function_name" {
  value = aws_lambda_function.authorizer.function_name
}

output "log_group_name" {
  value = aws_cloudwatch_log_group.lambda.name
}
