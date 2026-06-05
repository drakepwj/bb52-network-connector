"""AWS Lambda handler for WebSocket $connect events.

Deliberately trivial: $connect is the admission gate, NOT a data-writing step.
We don't know a matchId yet (the client hasn't said createMatch/joinMatch) and
the table is keyed by matchId, so there's nothing meaningful to write here.
Returning 2xx admits the socket; a non-2xx return rejects the handshake.

The player's row is written later, on createMatch/joinMatch, once matchId is
known. (If we add a shared demo key or authorizer, this is where it'd be enforced.)
"""


def lambda_handler(event, context):
    return {
        "statusCode": 200,
        "body": "Connected"
    }
