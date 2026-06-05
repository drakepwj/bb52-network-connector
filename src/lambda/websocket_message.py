"""AWS Lambda handler for WebSocket message routing ($default route).

Every client message that isn't $connect/$disconnect lands here. This handler's
only job is transport-level: pull the connectionId, parse the JSON envelope, and
hand a clean (event, connectionId, envelope) to the matchmaking router. All match
semantics live in matchmaking_handler so routing stays a thin, testable seam.

Malformed JSON is answered with an `error` message rather than a 5xx, so a bad
client frame never looks like a server fault.
"""
import json

from matchmaking_handler import route
from shared import utils


def lambda_handler(event, context):
    connection_id = event["requestContext"]["connectionId"]

    raw = event.get("body") or ""
    try:
        envelope = json.loads(raw)
    except (ValueError, TypeError):
        utils.post_to_connection(event, connection_id, {
            "version": "1.0",
            "type": "error",
            "payload": {"code": "badJson", "message": "message body was not valid JSON"},
        })
        return utils.build_response(400, "invalid JSON")

    if not isinstance(envelope, dict) or "type" not in envelope:
        utils.post_to_connection(event, connection_id, {
            "version": "1.0",
            "type": "error",
            "payload": {"code": "badEnvelope", "message": "message needs a 'type' field"},
        })
        return utils.build_response(400, "invalid envelope")

    return route(event, connection_id, envelope)
