// API Gateway WebSocket stub for BB52 signaling.

resource "aws_apigatewayv2_api" "websocket_api" {
  name          = "bb52-network-connector-websocket-${var.environment}"
  protocol_type = "WEBSOCKET"
  # Matches the protocol envelope key (`type`). We define no custom per-type routes,
  # so every message falls through to $default and is dispatched in code by `type`
  # (websocket_message -> matchmaking_handler.route). The expression therefore
  # changes no routing today, but it now honestly names the field we actually use,
  # instead of the tutorial-default `action` the stub shipped with. See STUDY-GUIDE §7.
  route_selection_expression = "$request.body.type"
}

resource "aws_apigatewayv2_stage" "default" {
  api_id      = aws_apigatewayv2_api.websocket_api.id
  name        = "$default"
  auto_deploy = true
}

# --- Lambda integration + routes --------------------------------------------
# One AWS_PROXY integration to the single router Lambda; all three route keys
# point at it. AWS_PROXY passes the raw event (requestContext.routeKey included)
# so router.py can dispatch. WebSocket integrations must be POST regardless of
# the client's protocol — it's the gateway->Lambda call, not the client call.

resource "aws_apigatewayv2_integration" "lambda" {
  api_id                    = aws_apigatewayv2_api.websocket_api.id
  integration_type          = "AWS_PROXY"
  integration_uri           = var.lambda_invoke_arn
  integration_method        = "POST"
  content_handling_strategy = "CONVERT_TO_TEXT"
}

# --- $connect authorizer ----------------------------------------------------
# REQUEST authorizer guarding the handshake with the shared demo key. The
# identity_sources line is the load-bearing part: by declaring the Authorization
# header as an identity source, API Gateway 401s any connect that omits it
# WITHOUT invoking the authorizer Lambda — so header-less abuse is free to reject.
# A connect that DOES send the header pays one cheap authorizer invocation to
# validate. WebSocket authorizers are never cached (the TTL knob is ignored on
# $connect), so every connection is validated fresh — fine for a string compare.

resource "aws_apigatewayv2_authorizer" "demo_key" {
  api_id           = aws_apigatewayv2_api.websocket_api.id
  authorizer_type  = "REQUEST"
  name             = "bb52-demo-key-${var.environment}"
  authorizer_uri   = var.authorizer_invoke_arn
  identity_sources = ["route.request.header.Authorization"]
}

# API Gateway must be allowed to invoke the authorizer function, same as it is
# for the router integration. Scoped to this API's authorizers.
resource "aws_lambda_permission" "apigw_invoke_authorizer" {
  statement_id  = "AllowAPIGatewayInvokeAuthorizer"
  action        = "lambda:InvokeFunction"
  function_name = var.authorizer_function_name
  principal     = "apigateway.amazonaws.com"
  source_arn    = "${aws_apigatewayv2_api.websocket_api.execution_arn}/authorizers/*"
}

resource "aws_apigatewayv2_route" "connect" {
  api_id             = aws_apigatewayv2_api.websocket_api.id
  route_key          = "$connect"
  target             = "integrations/${aws_apigatewayv2_integration.lambda.id}"
  authorization_type = "CUSTOM"
  authorizer_id      = aws_apigatewayv2_authorizer.demo_key.id
}

resource "aws_apigatewayv2_route" "disconnect" {
  api_id    = aws_apigatewayv2_api.websocket_api.id
  route_key = "$disconnect"
  target    = "integrations/${aws_apigatewayv2_integration.lambda.id}"
}

resource "aws_apigatewayv2_route" "default" {
  api_id    = aws_apigatewayv2_api.websocket_api.id
  route_key = "$default"
  target    = "integrations/${aws_apigatewayv2_integration.lambda.id}"
}

# Allow API Gateway to invoke the function. source_arn is scoped to THIS API
# (execution_arn) across any stage/route (/*/*), so only this API may invoke it.
resource "aws_lambda_permission" "apigw_invoke" {
  statement_id  = "AllowAPIGatewayInvoke"
  action        = "lambda:InvokeFunction"
  function_name = var.lambda_function_name
  principal     = "apigateway.amazonaws.com"
  source_arn    = "${aws_apigatewayv2_api.websocket_api.execution_arn}/*/*"
}

# api_endpoint is the bare host (no stage path); a WebSocket client must connect
# to <endpoint>/<stage>, so append the stage name to make this the real
# connectable URL. (The stage is "$default"; clients connect to .../$default.)
output "websocket_endpoint" {
  value = "${aws_apigatewayv2_api.websocket_api.api_endpoint}/${aws_apigatewayv2_stage.default.name}"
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