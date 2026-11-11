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
import secrets
from decimal import Decimal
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

# A match is keyed by a short, human-typeable 4-digit code (Armello-style join
# codes) instead of a UUID, so the matchId IS the join code. 4 digits = 10,000
# values, which is small: it forces a uniqueness check at create time (see
# claim_match_code) and is deliberately weak against guessing — acceptable for a
# friends-only demo, called out as a tradeoff in docs. Codes recycle when a match
# ends (rows deleted / TTL'd), so the space only needs to hold LIVE matches.
_CODE_DIGITS = 4

# Sentinel connectionId for a match's "reservation" row: a single item per code
# whose only job is to make the code claim atomic. Its key is fully determined by
# the code (matchId=code, connectionId=this sentinel), so a conditional put with
# attribute_not_exists gives us a real, race-free "claim this code or fail". It is
# NOT a player row — query_match filters it out so no caller ever sees it. The '#'
# prefix can't collide with a real API Gateway connectionId (those are opaque
# alphanumerics, no '#').
_RESERVATION_SK = "#MATCH"


def generate_match_code():
    """Mint a random 4-digit join code as a zero-padded string ('0042').

    secrets (not random) so the code isn't predictable from prior codes — a weak
    but free hardening on an inherently small space. Returns a string, not an int,
    so leading zeros survive (the matchId is text everywhere downstream).
    """
    return f"{secrets.randbelow(10 ** _CODE_DIGITS):0{_CODE_DIGITS}d}"


def claim_match_code(match_id):
    """Atomically reserve a join code by writing its reservation row.

    Writes the per-code sentinel item with a condition that it doesn't already
    exist. Two concurrent createMatch calls that generate the SAME code will both
    attempt this; DynamoDB's conditional put guarantees exactly one succeeds — the
    other gets ConditionalCheckFailedException and the caller retries with a new
    code. This is the single point that makes 4-digit codes collision-safe.

    Returns True if THIS call claimed the code, False if it was already taken.
    """
    now = int(time.time())
    try:
        _TABLE.put_item(
            Item={
                "matchId": match_id,
                "connectionId": _RESERVATION_SK,
                "expiresAt": now + _TTL_SECONDS,
            },
            ConditionExpression="attribute_not_exists(matchId) AND attribute_not_exists(connectionId)",
        )
        return True
    except ClientError as err:
        if err.response["Error"]["Code"] == "ConditionalCheckFailedException":
            return False
        raise


def release_match_code(match_id):
    """Delete a code's reservation row so the code is immediately reusable.

    Called when a match empties out (last player gone). Without this the code
    would stay claimed until its TTL (up to _TTL_SECONDS), needlessly shrinking
    the already-small 4-digit space. Like delete_connection, deleting an
    already-absent row is a harmless no-op, so this is safe to call unconditionally
    and safe under the concurrent leave/$disconnect race.
    """
    _TABLE.delete_item(Key={"matchId": match_id, "connectionId": _RESERVATION_SK})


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
      candidates         list of {ip, port, type} written ONLY on the host row,
                         relayed from the host's client (LAN + STUN public);
                         absent until the host reports connectionInfo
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
    """Return all PLAYER rows for a match, by base-table PK.

    Feeds both host selection (needs every row's connectedAt/isHost) and the
    connectionInfo fan-out (needs every connectionId). A Query on the partition
    key is a single, cheap, strongly-consistent-capable operation — no Scan.

    The per-code reservation row (connectionId == _RESERVATION_SK) is filtered out
    here, in ONE place, so no caller has to know it exists: host selection never
    considers it a candidate and the fan-out never tries to post to it. An empty
    result therefore means "no players" even if the code is still reserved.
    """
    resp = _TABLE.query(KeyConditionExpression=Key("matchId").eq(match_id))
    return [it for it in resp.get("Items", []) if it["connectionId"] != _RESERVATION_SK]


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


def promote_to_host(match_id, connection_id):
    """Flag an existing row as the host, without disturbing the rest of the row.

    update_item (NOT put_item) so we patch ONLY isHost and leave connectedAt,
    playerId, and any candidates intact. A full put_item here was a bug: it
    reset connectedAt to 'now' (corrupting the 'earliest connected wins' order for
    any future re-selection) and dropped attributes it didn't re-supply.

    The condition makes promotion safe under the concurrent leave/$disconnect
    race: attribute_exists(connectionId) means we only promote a row that still
    exists, and 'isHost <> :true' means we no-op if someone already promoted this
    row — so two racing invocations can't both announce a new host.

    Returns True if THIS call performed the promotion, False if the condition
    failed (row gone, or already host — i.e. someone else handled it). Catching
    ConditionalCheckFailedException here keeps boto3 exception types out of the
    matchmaking handler, which stays in domain terms (promoted: yes/no).
    """
    try:
        _TABLE.update_item(
            Key={"matchId": match_id, "connectionId": connection_id},
            UpdateExpression="SET isHost = :true",
            ConditionExpression="attribute_exists(connectionId) AND (attribute_not_exists(isHost) OR isHost <> :true)",
            ExpressionAttributeValues={":true": True},
        )
        return True
    except ClientError as err:
        if err.response["Error"]["Code"] == "ConditionalCheckFailedException":
            return False
        raise


def set_host_candidates(match_id, connection_id, candidates):
    """Record the host's reported connection candidates on its existing row.

    `candidates` is the list the host built client-side — typically its LAN address
    and its STUN-discovered public address (see message-protocol.md, "multi-
    candidate"). We persist the whole list so a player who joins LATER can be caught
    up with the same candidates the earlier joiners got (the connectionInfo
    catch-up in _join_match).

    update_item (not put_item) so we patch only this attribute and leave the row's
    identity, isHost flag, connectedAt, etc. untouched. RELAY, NOT AUTHOR: the
    connector stores the list opaquely and never inspects or constructs an address —
    it only ever validated the list's *shape*, upstream in the handler.
    """
    _TABLE.update_item(
        Key={"matchId": match_id, "connectionId": connection_id},
        UpdateExpression="SET candidates = :c",
        ExpressionAttributeValues={":c": candidates},
    )


class _DecimalEncoder(json.JSONEncoder):
    """JSON encoder that knows how to serialize DynamoDB's Decimals.

    The boto3 DynamoDB *resource* deserializes every number as a Decimal, so any
    numeric attribute READ BACK from the table (e.g. a candidate's port) is a
    Decimal, which stock json.dumps refuses to encode — a TypeError that crashed
    the late-joiner connectionInfo catch-up before the joiner ever got the host's
    address. Fixing it HERE, at the single serialization boundary, means no call
    site can reintroduce the bug regardless of which path its data came from.

    Whole values become int (a port stays 7777, not 7777.0 — candidates must
    round-trip verbatim); any fractional value falls back to float.
    """
    def default(self, o):
        if isinstance(o, Decimal):
            return int(o) if o % 1 == 0 else float(o)
        return super().default(o)


def post_to_connection(event, connection_id, message):
    """Push a message to one client over its WebSocket.

    The management-API endpoint is built from the *canonical* execute-api host
    (apiId + region + stage), NOT from requestContext.domainName. That distinction
    is load-bearing: when a client connects through the CUSTOM domain
    (bb52.brinelandstudios.com), domainName is the custom host and the custom domain is
    mapped at the ROOT — so the old `https://{domainName}/{stage}` produced
    `https://bb52.brinelandstudios.com/$default/@connections/...`, which doesn't exist
    (NotFoundException: "No method found matching route $default/@connections/..").
    The api-id host always carries the stage in its path, so this form works
    whether the connection arrived via the raw execute-api URL or the custom domain.
    `message` is a dict; it's JSON-encoded here so callers don't have to.

    Self-healing: if the client is already gone (GoneException, 410) we delete its
    stale row instead of crashing the fan-out for everyone else. Returns True if
    delivered, False if the connection was gone.
    """
    ctx = event["requestContext"]
    region = os.environ["AWS_REGION"]
    endpoint = f"https://{ctx['apiId']}.execute-api.{region}.amazonaws.com/{ctx['stage']}"
    client = boto3.client("apigatewaymanagementapi", endpoint_url=endpoint)
    try:
        client.post_to_connection(
            ConnectionId=connection_id,
            Data=json.dumps(message, cls=_DecimalEncoder).encode("utf-8"),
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
