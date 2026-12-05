"""REQUEST authorizer for $connect that checks a shared key in the Authorization header.

API Gateway rejects requests without the header before this function runs. The key
limits access but is not per-user authentication.
"""
import os

_DEMO_KEY = os.environ["DEMO_KEY"]

_EXPECTED = f"Bearer {_DEMO_KEY}"


def lambda_handler(event, context):
    """Allow or deny one connection."""
    headers = event.get("headers") or {}
    supplied = _get_header(headers, "Authorization")

    effect = "Allow" if supplied == _EXPECTED else "Deny"
    return _policy(effect, event["methodArn"])


def _get_header(headers, name):
    """Case-insensitive header lookup; returns "" if absent."""
    target = name.lower()
    for key, value in headers.items():
        if key.lower() == target:
            return value
    return ""


def _policy(effect, resource):
    """Build the IAM policy document that a WebSocket authorizer must return."""
    return {
        "principalId": "demo-client",
        "policyDocument": {
            "Version": "2012-10-17",
            "Statement": [
                {
                    "Action": "execute-api:Invoke",
                    "Effect": effect,
                    "Resource": resource,
                }
            ],
        },
    }
