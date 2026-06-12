"""Shared utilities for Lambda handlers.

Everything the four WebSocket handlers need to talk to DynamoDB and to push
messages back to clients lives here. Keeping it in one module means each handler
stays small and the data-access decisions (item shape, key usage, GSI) live in
exactly one place.
"""
import os
import json
import time
import hashlib
import boto3
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

# Created at import time (module scope) so a warm Lambda reuses the same client
# across invocations instead of paying connection setup on every request.
# Bracket access (not .get) is deliberate: if TABLE_NAME is missing we want a
# loud KeyError at cold start, not a silent None that fails mysteriously later.
_TABLE = boto3.resource("dynamodb").Table(os.environ["TABLE_NAME"])
GSI_NAME = "connection-gsi"

# How long a session row lives if nothing cleans it up. The TTL attribute is a
# safety net for crashed clients that never send $disconnect, NOT the primary
# cleanup path (that's delete_connection). 2 hours is generous for a demo match.
_TTL_SECONDS = 2 * 60 * 60


def build_response(status_code=200, body=None):
    """Shape a Lambda proxy response.

    For WebSocket routes API Gateway only really cares about statusCode, but a
    well-formed body keeps $default replies and HTTP-style testing sane.
    """
    return {
        "statusCode": status_code,
        "body": body or ""
    }


def make_player_id(display_name, connection_id):
    """Form a unique, human-readable playerId: '<displayName>#<disc>'.

    The client supplies the display name; the server owns the discriminator by
    hashing the connectionId (globally unique from API Gateway) into 4 hex chars.
    Hashing the whole id — not slicing its tail — uses all the entropy and yields
    a URL-safe hex disc (no base64 '='/'+'/'/'). Collision space is 16^4; at demo
    scale that's ample, but it is NOT a guarantee, so this stays cheap and
    lookup-free by design rather than claiming true global uniqueness. See
    message-protocol.md.
    """
    name = (display_name or "Player").strip() or "Player"
    discriminator = hashlib.sha1(connection_id.encode()).hexdigest()[:4]
    return f"{name}#{discriminator}"


def put_connection(match_id, connection_id, player_id, is_host):
    """Write (or overwrite) one player's row in a match.

    This function is the single definition of the item shape — every other read
    in the system assumes these attributes exist:
      matchId      (PK)  the match this player belongs to
      connectionId (SK)  the API Gateway WebSocket connection; also GSI hash key
      playerId           '<name>#<disc>' display identity
      isHost             bool, drives host re-selection on disconnect
      connectedAt        int epoch seconds; the 'earliest connected wins' host rule
      expiresAt          int epoch seconds; the TTL safety-net attribute
      hostIp / hostPort  written ONLY on the host row, relayed from STUN (absent until reported)
    """
    now = int(time.time())
    _TABLE.put_item(Item={
        "matchId": match_id,
        "connectionId": connection_id,
        "playerId": player_id,
        "isHost": is_host,
        "connectedAt": now,
        "expiresAt": now + _TTL_SECONDS,
    })


def query_match(match_id):
    """Return all player rows for a match, by base-table PK.

    Feeds both host selection (needs every row's connectedAt/isHost) and the
    connectionInfo fan-out (needs every connectionId). A Query on the partition
    key is a single, cheap, strongly-consistent-capable operation — no Scan.
    """
    resp = _TABLE.query(KeyConditionExpression=Key("matchId").eq(match_id))
    return resp.get("Items", [])


def find_connection(connection_id):
    """Look up a row by connectionId alone, via the reverse-lookup GSI.

    This is the helper the GSI exists for. On $disconnect API Gateway hands us
    ONLY a connectionId, but the base table is keyed by matchId — without the GSI
    we'd have to Scan the whole table. The GSI projects isHost (and matchId comes
    free as the base-table PK) so we learn enough to clean up and re-select a host.
    Returns the row dict or None.
    """
    resp = _TABLE.query(
        IndexName=GSI_NAME,
        KeyConditionExpression=Key("connectionId").eq(connection_id),
    )
    items = resp.get("Items", [])
    return items[0] if items else None


def delete_connection(match_id, connection_id):
    """Remove one player's row. Requires BOTH keys (composite primary key)."""
    _TABLE.delete_item(Key={
        "matchId": match_id,
        "connectionId": connection_id,
    })


def set_host_endpoint(match_id, connection_id, host_ip, host_port):
    """Record the host's STUN-reported endpoint on its existing row.

    update_item (not put_item) so we patch just these two attributes and leave the
    row's identity, isHost flag, connectedAt, etc. untouched. The endpoint is
    relayed from the host (see message-protocol.md) — the connector never authors it.
    """
    _TABLE.update_item(
        Key={"matchId": match_id, "connectionId": connection_id},
        UpdateExpression="SET hostIp = :ip, hostPort = :port",
        ExpressionAttributeValues={":ip": host_ip, ":port": host_port},
    )


def post_to_connection(event, connection_id, message):
    """Push a message to one client over its WebSocket.

    The management-API endpoint is derived from the *event* (domainName + stage)
    rather than hard-coded, so the same code works across stages/custom domains.
    `message` is a dict; it's JSON-encoded here so callers don't have to.

    Self-healing: if the client is already gone (GoneException, 410) we delete its
    stale row instead of crashing the fan-out for everyone else. Returns True if
    delivered, False if the connection was gone.
    """
    ctx = event["requestContext"]
    endpoint = f"https://{ctx['domainName']}/{ctx['stage']}"
    client = boto3.client("apigatewaymanagementapi", endpoint_url=endpoint)
    try:
        client.post_to_connection(
            ConnectionId=connection_id,
            Data=json.dumps(message).encode("utf-8"),
        )
        return True
    except ClientError as err:
        if err.response["Error"]["Code"] == "GoneException":
            # Stale connection: best-effort cleanup, don't re-raise.
            # matchId isn't known here, so look it up via the GSI first.
            row = find_connection(connection_id)
            if row:
                delete_connection(row["matchId"], connection_id)
            return False
        raise
