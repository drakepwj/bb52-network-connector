output "websocket_endpoint" {
  description = "WebSocket API endpoint URL"
  value       = module.api_gateway.websocket_endpoint
}

output "dynamodb_table_name" {
  description = "DynamoDB table name for session state"
  value       = module.dynamodb.table_name
}
