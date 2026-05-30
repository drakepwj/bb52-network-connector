"""AWS Lambda handler for WebSocket message routing."""

def lambda_handler(event, context):
    return {
        "statusCode": 200,
        "body": "Message received"
    }
