"""Single-Lambda entry point: dispatch on the WebSocket route key.

This service uses ONE Lambda function for all three WebSocket routes
($connect / $disconnect / $default). API Gateway sends every route to this same
function; we branch on `event.requestContext.routeKey` and call the matching
handler module.

Why one function instead of one-per-route (the decision, for the record):
- Two of the three routes ($disconnect, $default) need identical permissions
  (DynamoDB + execute-api:ManageConnections), so per-route IAM isolation buys
  little here — it would isolate exactly one near-empty role ($connect).
- A single warm pool means $default traffic keeps the function warm for all
  routes, reducing cold starts.
- It stays splittable later: the handlers are separate, independently-importable
  modules, so peeling one out into its own function is a localized change, not a
  rewrite.
See STUDY-GUIDE.md §6 for the full tradeoff.

The function's configured handler is `router.lambda_handler`.
"""
from shared import utils

import websocket_connect
import websocket_disconnect
import websocket_message


def lambda_handler(event, context):
    route_key = event.get("requestContext", {}).get("routeKey")

    if route_key == "$connect":
        return websocket_connect.lambda_handler(event, context)
    if route_key == "$disconnect":
        return websocket_disconnect.lambda_handler(event, context)
    if route_key == "$default":
        return websocket_message.lambda_handler(event, context)

    # Unknown route key: shouldn't happen if API Gateway is wired to only these
    # three routes, but fail closed with a clear signal rather than a 200.
    return utils.build_response(400, f"unhandled route: {route_key!r}")
