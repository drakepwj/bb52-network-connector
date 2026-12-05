"""Single Lambda entry point that dispatches on the WebSocket route key.

One function serves $connect, $disconnect and $default. The handlers are separate
modules, so they can be split into separate functions later.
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

    return utils.build_response(400, f"unhandled route: {route_key!r}")
