"""GET /tasks - list the signed-in user's tasks, newest first.

Optional query parameters:
  limit       Page size, 1-100 (default 50).
  next_token  Value of "next_token" from the previous page's response.
"""

import base64
import json

from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

from common import response, get_user_id, table

USER_INDEX = "user-tasks-index"
DEFAULT_LIMIT = 50
MAX_LIMIT = 100


def _encode_token(last_key):
    return base64.urlsafe_b64encode(json.dumps(last_key).encode()).decode()


def _decode_token(token):
    key = json.loads(base64.urlsafe_b64decode(token.encode()))
    if not isinstance(key, dict):
        raise ValueError("invalid token")
    return key


def lambda_handler(event, context):
    user_id = get_user_id(event)
    if not user_id:
        return response(401, {"message": "Unauthorized"})

    params = event.get("queryStringParameters") or {}

    try:
        limit = int(params.get("limit", DEFAULT_LIMIT))
    except ValueError:
        return response(400, {"message": "limit must be an integer"})
    if not 1 <= limit <= MAX_LIMIT:
        return response(400, {"message": f"limit must be between 1 and {MAX_LIMIT}"})

    query = {
        "IndexName": USER_INDEX,
        # The partition key is the caller's ID, so the query can only ever
        # return this user's tasks.
        "KeyConditionExpression": Key("user_id").eq(user_id),
        "ScanIndexForward": False,  # newest created_at first
        "Limit": limit,
    }

    if params.get("next_token"):
        try:
            start_key = _decode_token(params["next_token"])
        except (ValueError, TypeError):
            return response(400, {"message": "Invalid next_token"})
        # A token must come from this user's own listing.
        if start_key.get("user_id") != user_id:
            return response(400, {"message": "Invalid next_token"})
        query["ExclusiveStartKey"] = start_key

    try:
        result = table.query(**query)
    except ClientError as e:
        if e.response["Error"]["Code"] == "ValidationException":
            return response(400, {"message": "Invalid next_token"})
        print(f"Error listing tasks: {e}")
        return response(500, {"message": "Error listing tasks"})

    body = {"tasks": result.get("Items", []), "count": result.get("Count", 0)}
    if "LastEvaluatedKey" in result:
        body["next_token"] = _encode_token(result["LastEvaluatedKey"])
    return response(200, body)
