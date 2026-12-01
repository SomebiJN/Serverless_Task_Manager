"""DELETE /tasks/{task_id} - delete a task owned by the signed-in user."""

from botocore.exceptions import ClientError

from common import get_task_id, get_user_id, response, table


def lambda_handler(event, context):
    user_id = get_user_id(event)
    if not user_id:
        return response(401, {"message": "Unauthorized"})

    task_id = get_task_id(event)
    if not task_id:
        return response(400, {"message": "task_id is required"})

    try:
        table.delete_item(
            Key={"task_id": task_id},
            # Only delete a task that exists and belongs to the caller.
            ConditionExpression="attribute_exists(task_id) AND user_id = :user_id",
            ExpressionAttributeValues={":user_id": user_id},
        )
    except ClientError as e:
        if e.response["Error"]["Code"] == "ConditionalCheckFailedException":
            return response(404, {"message": "Task not found"})
        print(f"Error deleting task {task_id}: {e}")
        return response(500, {"message": "Error deleting task"})

    return response(200, {"message": "Task deleted successfully"})
