"""AWS Lambda handler for WebSocket $connect events."""

def lambda_handler(event, context):
    return {
        "statusCode": 200,
        "body": "Connected"
    }
