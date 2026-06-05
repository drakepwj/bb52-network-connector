// API Gateway WebSocket stub for BB52 signaling.

resource "aws_apigatewayv2_api" "websocket_api" {
  name                       = "bb52-network-connector-websocket-${var.environment}"
  protocol_type              = "WEBSOCKET"
  route_selection_expression = "$request.body.action"
}

resource "aws_apigatewayv2_stage" "default" {
  api_id      = aws_apigatewayv2_api.websocket_api.id
  name        = "$default"
  auto_deploy = true
}

output "websocket_endpoint" {
  value = aws_apigatewayv2_api.websocket_api.api_endpoint
}

output "api_id" {
  value = aws_apigatewayv2_api.websocket_api.id
}

output "stage_name" {
  value = aws_apigatewayv2_stage.default.name
}

output "execution_arn" {
  description = "API execution ARN; used to scope the Lambda's execute-api:ManageConnections permission to this API/stage only"
  value       = aws_apigatewayv2_api.websocket_api.execution_arn
}