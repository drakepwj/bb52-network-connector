"""Shared utilities for Lambda handlers."""
import os
import json
import time
import boto3
from boto3.dynamodb.conditions import Key

def build_response(status_code=200, body=None):
    return {
        "statusCode": status_code,
        "body": body or ""
    }
