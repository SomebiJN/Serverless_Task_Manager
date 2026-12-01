"""POST /tasks - create a task owned by the signed-in user."""

import uuid
from datetime import datetime, timezone

from common import get_user_id, parse_body, response, table


def lambda_handler(event, context):
    user_id = get_user_id(event)
    if not user_id:
        return response(401, {"message": "Unauthorized"})

    try:
        data = parse_body(event)
    except ValueError:
        return response(400, {"message": "Request body must be a valid JSON object"})

    task_id = str(uuid.uuid4())
    timestamp = datetime.now(timezone.utc).isoformat()

    item = {
        "task_id": task_id,
        "user_id": user_id,
        "title": data.get("title", "Untitled Task"),
        "description": data.get("description", ""),
        "status": data.get("status", "pending"),
        "priority": data.get("priority", "medium"),
        "created_at": timestamp,
        "updated_at": timestamp,
        "due_date": data.get("due_date", "N/A"),
        "assigned_to": data.get("assigned_to"),
        "category": data.get("category", "general"),
        "tags": data.get("tags", []),
        "attachments": data.get("attachments", []),
    }

    try:
        table.put_item(Item=item, ConditionExpression="attribute_not_exists(task_id)")
    except Exception as e:
        print(f"Error creating task: {e}")
        return response(500, {"message": "Error creating task"})

    return response(201, {"message": "Task created successfully", "task": item})
