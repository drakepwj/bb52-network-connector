"""AWS Lambda handler for WebSocket $disconnect events."""

def lambda_handler(event, context):
    return {
        "statusCode": 200,
        "body": "Disconnected"
    }
