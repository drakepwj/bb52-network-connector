"""Handler for $default: parses the message envelope and passes it to the matchmaking router."""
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
