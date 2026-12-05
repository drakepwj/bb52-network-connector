"""DynamoDB access and WebSocket messaging shared by the Lambda handlers."""
import os
import json
import time
import hashlib
import secrets
from decimal import Decimal
import boto3
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

_TABLE = boto3.resource("dynamodb").Table(os.environ["TABLE_NAME"])
GSI_NAME = "connection-gsi"

# Fallback expiry for rows left behind by clients that never disconnect cleanly.
_TTL_SECONDS = 2 * 60 * 60

_CODE_DIGITS = 4

# Sort key of the row that reserves a join code. It is not a player.
_RESERVATION_SK = "#MATCH"


def generate_match_code():
    """Return a random zero-padded four-digit join code."""
    return f"{secrets.randbelow(10 ** _CODE_DIGITS):0{_CODE_DIGITS}d}"


def claim_match_code(match_id):
    """Reserve a join code with a conditional write. Returns False if it is taken."""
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
    """Delete a join code's reservation row so the code can be reused."""
    _TABLE.delete_item(Key={"matchId": match_id, "connectionId": _RESERVATION_SK})


def build_response(status_code=200, body=None):
    """Build a Lambda proxy response."""
    return {
        "statusCode": status_code,
        "body": body or ""
    }


def make_player_id(display_name, connection_id):
    """Return '<displayName>#<4 hex chars>', derived from a hash of the connection ID."""
    name = (display_name or "Player").strip() or "Player"
    discriminator = hashlib.sha1(connection_id.encode()).hexdigest()[:4]
    return f"{name}#{discriminator}"


def put_connection(match_id, connection_id, player_id, is_host):
    """Write a player's row. expiresAt is the table's TTL attribute."""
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
    """Return all player rows for a match, excluding the code reservation row."""
    resp = _TABLE.query(KeyConditionExpression=Key("matchId").eq(match_id))
    return [it for it in resp.get("Items", []) if it["connectionId"] != _RESERVATION_SK]


def find_connection(connection_id):
    """Look up a row by connection ID using the secondary index."""
    resp = _TABLE.query(
        IndexName=GSI_NAME,
        KeyConditionExpression=Key("connectionId").eq(connection_id),
    )
    items = resp.get("Items", [])
    return items[0] if items else None


def delete_connection(match_id, connection_id):
    """Delete a player's row."""
    _TABLE.delete_item(Key={
        "matchId": match_id,
        "connectionId": connection_id,
    })


def promote_to_host(match_id, connection_id):
    """Set isHost with a conditional update. Returns False if the condition fails."""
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
    """Store the host's connection candidates for players who join later."""
    _TABLE.update_item(
        Key={"matchId": match_id, "connectionId": connection_id},
        UpdateExpression="SET candidates = :c",
        ExpressionAttributeValues={":c": candidates},
    )


class _DecimalEncoder(json.JSONEncoder):
    """JSON encoder for the Decimal values that DynamoDB returns."""
    def default(self, o):
        if isinstance(o, Decimal):
            return int(o) if o % 1 == 0 else float(o)
        return super().default(o)


def post_to_connection(event, connection_id, message):
    """Send a message to one client. Deletes the row and returns False if the client is gone."""
    # Use the execute-api host: requestContext.domainName is the custom domain when
    # clients connect through it, and the management API isn't available there.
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
            row = find_connection(connection_id)
            if row:
                delete_connection(row["matchId"], connection_id)
            return False
        raise
