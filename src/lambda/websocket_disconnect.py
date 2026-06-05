"""AWS Lambda handler for WebSocket $disconnect events.

$disconnect hands us ONLY a connectionId (no matchId, no body). That's the whole
reason the reverse-lookup GSI exists: find the row by connectionId, learn its
matchId and whether it was the host, delete it, and re-select a host if needed.

The cleanup + host-reselection logic is identical to an explicit `leave`, so we
delegate to the matchmaking handler's handle_leave rather than duplicate it.

Note: disconnect cleanup is best-effort. We never reject a $disconnect (the socket
is already gone); we just try to leave the table consistent. The TTL attribute is
the backstop if this ever fails.
"""
from matchmaking_handler import handle_leave


def lambda_handler(event, context):
    connection_id = event["requestContext"]["connectionId"]
    return handle_leave(event, connection_id)
