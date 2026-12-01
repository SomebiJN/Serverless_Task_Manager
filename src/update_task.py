"""PUT /tasks/{task_id} - update fields on a task owned by the signed-in user."""

from datetime import datetime, timezone

from botocore.exceptions import ClientError

from common import EDITABLE_FIELDS, get_task_id, get_user_id, parse_body, response, table


def lambda_handler(event, context):
    user_id = get_user_id(event)
    if not user_id:
        return response(401, {"message": "Unauthorized"})

    task_id = get_task_id(event)
    if not task_id:
        return response(400, {"message": "task_id is required"})

    try:
        data = parse_body(event)
    except ValueError:
        return response(400, {"message": "Request body must be a valid JSON object"})

    updates = {field: data[field] for field in EDITABLE_FIELDS if field in data}
    if not updates:
        return response(
            400,
            {"message": "No updatable fields provided", "allowed_fields": list(EDITABLE_FIELDS)},
        )
    updates["updated_at"] = datetime.now(timezone.utc).isoformat()

    # Use placeholders for every name/value: several fields (e.g. "status") are
    # DynamoDB reserved words.
    names = {"#task_id": "task_id", "#user_id": "user_id"}
    values = {":user_id": user_id}
    set_clauses = []
    for i, (field, value) in enumerate(updates.items()):
        names[f"#f{i}"] = field
        values[f":v{i}"] = value
        set_clauses.append(f"#f{i} = :v{i}")

    try:
        result = table.update_item(
            Key={"task_id": task_id},
            UpdateExpression="SET " + ", ".join(set_clauses),
            # Only update a task that exists and belongs to the caller.
            ConditionExpression="attribute_exists(#task_id) AND #user_id = :user_id",
            ExpressionAttributeNames=names,
            ExpressionAttributeValues=values,
            ReturnValues="ALL_NEW",
        )
    except ClientError as e:
        if e.response["Error"]["Code"] == "ConditionalCheckFailedException":
            return response(404, {"message": "Task not found"})
        print(f"Error updating task {task_id}: {e}")
        return response(500, {"message": "Error updating task"})

    return response(200, {"message": "Task updated successfully", "task": result["Attributes"]})
