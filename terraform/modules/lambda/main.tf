// Lambda module stub.

resource "aws_lambda_function" "websocket_handler" {
  function_name = "bb52-network-connector-websocket-${var.environment}"
  role          = aws_iam_role.lambda_role.arn
  handler       = "websocket_message.lambda_handler"
  runtime       = "python3.12"
  filename      = "./function.zip"
  source_code_hash = filebase64sha256("./function.zip")
}

resource "aws_iam_role" "lambda_role" {
  name = "bb52-network-connector-lambda-role-${var.environment}"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Action    = "sts:AssumeRole"
        Effect    = "Allow"
        Principal = {
          Service = "lambda.amazonaws.com"
        }
      }
    ]
  })
}
