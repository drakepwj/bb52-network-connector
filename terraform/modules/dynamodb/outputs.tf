output "table_name" {
  description = "DynamoDB table name for match sessions"
  value       = aws_dynamodb_table.session_table.name
}

output "table_arn" {
  description = "DynamoDB table ARN (for least-privilege IAM)"
  value       = aws_dynamodb_table.session_table.arn
}

output "table_gsi_arn" {
  description = "ARN of the reverse-lookup GSI (table ARN + /index/<name>); the GSI is a distinct resource for IAM purposes"
  value       = "${aws_dynamodb_table.session_table.arn}/index/connection-gsi"
}
