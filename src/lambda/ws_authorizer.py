"""AWS Lambda REQUEST authorizer for the WebSocket $connect route.

This is the admission gate that keeps the open internet from billing us. It runs
BEFORE the main router Lambda on every new connection and either admits the
socket or denies it. A shared demo key (the `Authorization` header) is the
credential.

Why an authorizer and not a check inside $connect:
  API Gateway runs the authorizer first and, crucially, does a free pre-check on
  the configured identity source (the Authorization header). A connection with NO
  Authorization header is rejected with a 401 WITHOUT invoking this function at
  all — so an attacker spamming header-less connects costs us nothing. Only a
  connection that bothers to send a header burns one (cheap) authorizer
  invocation to validate it. Enforcing the key inside the $connect handler would
  instead pay for the connect + handler invocation before rejecting. See
  STUDY-GUIDE / api_gateway module for the identity-source wiring.

Honest scope: the key ships inside the game client, so a determined owner can
extract it. This stops the open internet and opportunistic abuse — it is NOT
per-user auth. The README frames that as an intentional non-goal. The $5 budget
alarm is the backstop for the can't-stop-an-insider case.

REQUEST authorizers for WebSocket return an IAM POLICY DOCUMENT (not a simple
allow/deny boolean), authorizing or denying execute-api:Invoke on the connecting
route. That policy shape is the non-obvious part; _policy() builds it.
"""
import os

# Read at cold start; a missing secret is a deploy error, so fail loud (KeyError)
# rather than silently admitting everyone with an empty-string compare.
_DEMO_KEY = os.environ["DEMO_KEY"]

# The header value is "Bearer <key>" (matches demo_client.py and the game client).
_EXPECTED = f"Bearer {_DEMO_KEY}"


def lambda_handler(event, context):
    """Admit or deny one $connect handshake.

    API Gateway has already guaranteed the Authorization header is present and
    non-empty (it's the configured identity source; a missing one is 401'd before
    we run). So here we only have to check that it MATCHES.
    """
    headers = event.get("headers") or {}
    # API Gateway preserves the client's header casing; normalize so "Authorization"
    # and "authorization" both work regardless of how the client sent it.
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
    """Build the IAM policy document a WebSocket REQUEST authorizer must return.

    `principalId` is required but unused by us (no per-user identity in a shared
    key). The statement authorizes/denies execute-api:Invoke on the route ARN API
    Gateway handed us, which is exactly the connection being established.
    """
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
