// API Gateway WebSocket stub for BB52 signaling.

resource "aws_apigatewayv2_api" "websocket_api" {
  name                       = "bb52-network-connector-websocket-${var.environment}"
  protocol_type              = "WEBSOCKET"
  route_selection_expression = "$request.body.action"
}

output "websocket_endpoint" {
  value = aws_apigatewayv2_api.websocket_api.api_endpoint
}
