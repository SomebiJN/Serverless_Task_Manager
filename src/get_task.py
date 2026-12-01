"""GET /tasks/{task_id} - return a task if it belongs to the signed-in user."""

from common import get_task_id, get_user_id, response, table


def lambda_handler(event, context):
    user_id = get_user_id(event)
    if not user_id:
        return response(401, {"message": "Unauthorized"})

    task_id = get_task_id(event)
    if not task_id:
        return response(400, {"message": "task_id is required"})

    item = table.get_item(Key={"task_id": task_id}).get("Item")

    # Someone else's task is reported as "not found" so we don't reveal that it exists.
    if not item or item.get("user_id") != user_id:
        return response(404, {"message": "Task not found"})

    return response(200, {"message": "Task retrieved successfully", "task": item})
