"""Shared utilities for Lambda handlers."""

def build_response(status_code=200, body=None):
    return {
        "statusCode": status_code,
        "body": body or ""
    }
