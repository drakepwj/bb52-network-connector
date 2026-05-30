// Networking and observability stub.
resource "aws_cloudwatch_log_group" "lambda_log_group" {
  name              = "/aws/lambda/bb52-network-connector-${var.environment}"
  retention_in_days = 7
}
