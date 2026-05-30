output "table_name" {
  description = "DynamoDB table name for match sessions"
  value       = aws_dynamodb_table.session_table.name
}
