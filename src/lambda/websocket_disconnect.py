"""Handler for $disconnect. Cleanup is the same as for an explicit leave message."""
from matchmaking_handler import handle_leave


def lambda_handler(event, context):
    connection_id = event["requestContext"]["connectionId"]
    return handle_leave(event, connection_id)
