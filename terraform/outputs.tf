output "websocket_endpoint" {
  description = "Default API Gateway WebSocket endpoint (wss://<api-id>.execute-api.<region>.amazonaws.com/<stage>)"
  value       = module.api_gateway.websocket_endpoint
}

output "websocket_custom_url" {
  description = "Custom-domain wss:// URL clients should connect to"
  value       = module.dns.websocket_custom_url
}

output "dynamodb_table_name" {
  description = "DynamoDB table name for session state"
  value       = module.dynamodb.table_name
}

output "lambda_log_group_name" {
  description = "CloudWatch log group for the router Lambda (for tailing during the demo)"
  value       = module.lambda.log_group_name
}
