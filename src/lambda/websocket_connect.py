"""Handler for $connect.

Authorization happens earlier, in ws_authorizer. Nothing is written here because the
match is unknown until the client sends createMatch or joinMatch.
"""


def lambda_handler(event, context):
    return {
        "statusCode": 200,
        "body": "Connected"
    }
