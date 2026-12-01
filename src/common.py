"""Shared helpers for the task Lambda functions."""

import json
import os
from decimal import Decimal

import boto3

TABLE_NAME = os.environ.get("TABLE_NAME", "tasks-table")
table = boto3.resource("dynamodb").Table(TABLE_NAME)

# Fields a client is allowed to set on create/update. task_id, user_id and the
# timestamps are always controlled by the server.
EDITABLE_FIELDS = (
    "title",
    "description",
    "status",
    "priority",
    "due_date",
    "assigned_to",
    "category",
    "tags",
    "attachments",
)


def _json_default(value):
    # DynamoDB returns numbers as Decimal, which json can't serialise.
    if isinstance(value, Decimal):
        return int(value) if value % 1 == 0 else float(value)
    if isinstance(value, set):
        return list(value)
    raise TypeError(f"Object of type {type(value).__name__} is not JSON serializable")


def response(status_code, body):
    return {
        "statusCode": status_code,
        "headers": {"Content-Type": "application/json"},
        "body": json.dumps(body, default=_json_default),
    }


def get_user_id(event):
    """Return the Cognito user's ID (the `sub` claim) set by the API Gateway authorizer."""
    request_context = event.get("requestContext") or {}
    authorizer = request_context.get("authorizer") or {}
    claims = authorizer.get("claims") or {}
    return claims.get("sub")


def get_task_id(event):
    return (event.get("pathParameters") or {}).get("task_id")


def parse_body(event):
    """Parse the JSON request body. Raises ValueError if it isn't a JSON object."""
    raw = event.get("body") or "{}"
    # DynamoDB rejects Python floats, so parse decimals as Decimal.
    data = json.loads(raw, parse_float=Decimal)
    if not isinstance(data, dict):
        raise ValueError("Request body must be a JSON object")
    return data
