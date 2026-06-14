// Lambda module: one function serving all three WebSocket routes via router.py,
// with a least-privilege IAM role and an explicit, retention-bounded log group.

data "aws_caller_identity" "current" {}
data "aws_region" "current" {}

locals {
  function_name   = "bb52-network-connector-websocket-${var.environment}"
  authorizer_name = "bb52-network-connector-authorizer-${var.environment}"
  # `make package` writes build/function.zip at the repo root. path.root is the
  # root terraform/ dir, so the artifact is one level up. Keeping the build outside
  // the module avoids a brittle module-relative ./function.zip.
  package_path = "${path.root}/../build/function.zip"

  # ManageConnections (PostToConnection) scope. We deliberately do NOT scope this to
  # a single API's execution ARN: the routes/integration live in the api_gateway
  # module, which references THIS module's invoke ARN — importing the API's
  # execution ARN back here would form a module dependency cycle
  # (lambda -> api_gateway -> lambda). Instead we scope to all execute-api in this
  # account+region. The loosening is bounded: ManageConnections can only act on
  # connections of APIs in this very account/region, which we own. See STUDY-GUIDE §7.
  execute_api_scope = "arn:aws:execute-api:${data.aws_region.current.region}:${data.aws_caller_identity.current.account_id}:*"
}

resource "aws_lambda_function" "websocket_handler" {
  function_name = local.function_name
  role          = aws_iam_role.lambda_role.arn
  # Single entry point; router.py dispatches on requestContext.routeKey.
  handler  = "router.lambda_handler"
  runtime  = "python3.12"
  filename = local.package_path
  # Recomputed whenever the zip changes so `apply` redeploys new code.
  source_code_hash = filebase64sha256(local.package_path)

  environment {
    variables = {
      # utils.py reads this at cold start via os.environ["TABLE_NAME"] (fails loud
      # if absent). This is the wiring the handler depends on.
      TABLE_NAME = var.table_name
    }
  }

  # Make the function depend on the log group existing first, so the group's
  # retention setting applies instead of Lambda auto-creating a never-expiring one.
  depends_on = [aws_cloudwatch_log_group.lambda]
}

# --- $connect authorizer -----------------------------------------------------
# Separate function (same zip) that runs BEFORE the router on every connect and
# validates the shared demo key. Kept distinct from the router so it carries its
# OWN minimal role (logs only — no DynamoDB, no execute-api), and so a
# header-less connect is rejected by API Gateway before any of OUR code runs.
# See src/lambda/ws_authorizer.py for why the gate lives here, not in $connect.

resource "aws_lambda_function" "authorizer" {
  function_name = local.authorizer_name
  role          = aws_iam_role.authorizer_role.arn
  handler       = "ws_authorizer.lambda_handler"
  runtime       = "python3.12"
  # Rides along in the same artifact as the router; ws_authorizer.py is just
  # another module in build/function.zip (see Makefile `package`).
  filename         = local.package_path
  source_code_hash = filebase64sha256(local.package_path)

  environment {
    variables = {
      # The shared demo key, compared against the Authorization header. Sourced
      # from a sensitive root variable, never committed. See variables.tf.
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

# The authorizer only writes its own logs — it touches no other AWS service, so
# this is the entire grant. (A string compare needs no DynamoDB or execute-api.)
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

# Explicit log group: name MUST be /aws/lambda/<function-name> (the path Lambda
# writes to) so we own retention rather than letting it default to "never expire".
resource "aws_cloudwatch_log_group" "lambda" {
  name              = "/aws/lambda/${local.function_name}"
  retention_in_days = var.log_retention_days
}

# --- IAM ---------------------------------------------------------------------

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

# One customer-managed policy granting EXACTLY what the handlers call — no more.
# (We deliberately do NOT attach AWSLambdaBasicExecutionRole, which grants Logs
# on "*"; we scope Logs to this function's group instead.)
resource "aws_iam_role_policy" "lambda_policy" {
  name = "bb52-network-connector-lambda-policy-${var.environment}"
  role = aws_iam_role.lambda_role.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        # DynamoDB: the exact actions utils.py performs, scoped to this table AND
        # its reverse-lookup GSI. A Query on the index is authorized against the
        # index ARN, so both resources are required.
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
        # PostToConnection (push messages back to clients) against the @connections
        # management API. We grant BOTH execute-api:ManageConnections AND
        # execute-api:Invoke: the AWS docs name ManageConnections as the action for
        # @connections, but the runtime on this API actually authorizes the call
        # against execute-api:Invoke on the @connections resource (the live error
        # was: "not authorized to perform: execute-api:Invoke on ...
        # /@connections/<id>"). Granting both is the robust, widely-used fix and
        # keeps us correct regardless of which action the check uses.
        #
        # Resource uses the scope's bare trailing '*' (no extra '/…'): a
        # @connections ARN is api-id/stage/POST/$default/@connections/<id> — five
        # '/'-delimited segments — and a lone trailing '*' matches the whole tail.
        Sid    = "ManageWebSocketConnections"
        Effect = "Allow"
        Action = [
          "execute-api:ManageConnections",
          "execute-api:Invoke",
        ]
        Resource = local.execute_api_scope
      },
      {
        # CloudWatch Logs, scoped to this function's log group only.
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

# --- outputs -----------------------------------------------------------------

output "function_name" {
  value = aws_lambda_function.websocket_handler.function_name
}

output "function_arn" {
  value = aws_lambda_function.websocket_handler.arn
}

# Needed in Day 3 for aws_lambda_permission (so API Gateway may invoke this).
output "function_invoke_arn" {
  value = aws_lambda_function.websocket_handler.invoke_arn
}

# The authorizer's invoke ARN + name, consumed by the api_gateway module to wire
# the aws_apigatewayv2_authorizer and grant API Gateway permission to invoke it.
output "authorizer_invoke_arn" {
  value = aws_lambda_function.authorizer.invoke_arn
}

output "authorizer_function_name" {
  value = aws_lambda_function.authorizer.function_name
}

output "log_group_name" {
  value = aws_cloudwatch_log_group.lambda.name
}
