"""Unit tests for the task Lambdas against a mocked DynamoDB table (moto)."""

import importlib
import json
import sys
from pathlib import Path

import boto3
import pytest
from moto import mock_aws

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

ALICE = "alice-sub"
BOB = "bob-sub"


@pytest.fixture
def handlers(monkeypatch):
    monkeypatch.setenv("AWS_DEFAULT_REGION", "us-west-2")
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    monkeypatch.setenv("TABLE_NAME", "tasks-table")
    with mock_aws():
        boto3.client("dynamodb").create_table(
            TableName="tasks-table",
            BillingMode="PAY_PER_REQUEST",
            KeySchema=[{"AttributeName": "task_id", "KeyType": "HASH"}],
            AttributeDefinitions=[
                {"AttributeName": name, "AttributeType": "S"}
                for name in ("task_id", "user_id", "created_at")
            ],
            GlobalSecondaryIndexes=[{
                "IndexName": "user-tasks-index",
                "KeySchema": [
                    {"AttributeName": "user_id", "KeyType": "HASH"},
                    {"AttributeName": "created_at", "KeyType": "RANGE"},
                ],
                "Projection": {"ProjectionType": "ALL"},
            }],
        )
        # Reload so the module-level table handle binds to the mocked table.
        mods = {}
        for name in ("common", "create_task", "get_task", "update_task", "delete_task", "list_tasks"):
            mods[name] = importlib.reload(importlib.import_module(name))
        yield mods


def event(user=None, task_id=None, body=None, query=None):
    e = {"requestContext": {}, "pathParameters": None, "body": None,
         "queryStringParameters": query}
    if user:
        e["requestContext"]["authorizer"] = {"claims": {"sub": user}}
    if task_id:
        e["pathParameters"] = {"task_id": task_id}
    if body is not None:
        e["body"] = body if isinstance(body, str) else json.dumps(body)
    return e


def call(handlers, name, **kwargs):
    res = handlers[name].lambda_handler(event(**kwargs), None)
    return res["statusCode"], json.loads(res["body"])


def create(handlers, user, **body):
    status, data = call(handlers, "create_task", user=user, body=body)
    assert status == 201
    return data["task"]


def test_create_stores_owner_and_generates_id(handlers):
    task = create(handlers, ALICE, title="Write tests", estimate=1.5)
    assert task["user_id"] == ALICE
    assert task["task_id"]
    assert task["title"] == "Write tests"
    assert task["status"] == "pending"


def test_create_ignores_client_supplied_owner(handlers):
    task = create(handlers, ALICE, user_id=BOB, task_id="chosen-id")
    assert task["user_id"] == ALICE
    assert task["task_id"] != "chosen-id"


def test_create_rejects_bad_json(handlers):
    assert call(handlers, "create_task", user=ALICE, body="not json")[0] == 400
    assert call(handlers, "create_task", user=ALICE, body="[1, 2]")[0] == 400


@pytest.mark.parametrize("name", ["create_task", "get_task", "update_task", "delete_task", "list_tasks"])
def test_missing_identity_is_unauthorized(handlers, name):
    assert call(handlers, name, task_id="x", body={"title": "t"})[0] == 401


def test_get_own_task(handlers):
    task = create(handlers, ALICE, title="Mine", priority=3)
    status, data = call(handlers, "get_task", user=ALICE, task_id=task["task_id"])
    assert status == 200
    assert data["task"]["title"] == "Mine"
    assert data["task"]["priority"] == 3  # Decimal round-trips to JSON


def test_get_other_users_task_is_not_found(handlers):
    task = create(handlers, ALICE)
    assert call(handlers, "get_task", user=BOB, task_id=task["task_id"])[0] == 404
    assert call(handlers, "get_task", user=ALICE, task_id="missing")[0] == 404


def test_update_own_task(handlers):
    task = create(handlers, ALICE, title="Old")
    status, data = call(
        handlers, "update_task", user=ALICE, task_id=task["task_id"],
        body={"title": "New", "status": "done", "user_id": BOB, "created_at": "x"},
    )
    assert status == 200
    updated = data["task"]
    assert updated["title"] == "New"
    assert updated["status"] == "done"
    assert updated["user_id"] == ALICE  # owner can't be changed
    assert updated["created_at"] == task["created_at"]
    assert updated["updated_at"] >= task["updated_at"]


def test_update_other_users_or_missing_task_is_not_found(handlers):
    task = create(handlers, ALICE, title="Old")
    assert call(handlers, "update_task", user=BOB, task_id=task["task_id"], body={"title": "Hacked"})[0] == 404
    assert call(handlers, "update_task", user=ALICE, task_id="missing", body={"title": "x"})[0] == 404
    _, data = call(handlers, "get_task", user=ALICE, task_id=task["task_id"])
    assert data["task"]["title"] == "Old"


def test_update_requires_fields(handlers):
    task = create(handlers, ALICE)
    assert call(handlers, "update_task", user=ALICE, task_id=task["task_id"], body={})[0] == 400
    assert call(handlers, "update_task", user=ALICE, task_id=task["task_id"], body="oops")[0] == 400


def test_delete(handlers):
    task = create(handlers, ALICE)
    assert call(handlers, "delete_task", user=BOB, task_id=task["task_id"])[0] == 404
    assert call(handlers, "get_task", user=ALICE, task_id=task["task_id"])[0] == 200
    assert call(handlers, "delete_task", user=ALICE, task_id=task["task_id"])[0] == 200
    assert call(handlers, "get_task", user=ALICE, task_id=task["task_id"])[0] == 404
    assert call(handlers, "delete_task", user=ALICE, task_id=task["task_id"])[0] == 404


def test_list_returns_only_own_tasks_newest_first(handlers):
    first = create(handlers, ALICE, title="first")
    second = create(handlers, ALICE, title="second")
    create(handlers, BOB, title="bob's")

    status, data = call(handlers, "list_tasks", user=ALICE)
    assert status == 200
    assert [t["task_id"] for t in data["tasks"]] == [second["task_id"], first["task_id"]]
    assert all(t["user_id"] == ALICE for t in data["tasks"])
    assert "next_token" not in data

    status, data = call(handlers, "list_tasks", user="nobody-sub")
    assert status == 200
    assert data["tasks"] == []


def test_list_paginates(handlers):
    ids = {create(handlers, ALICE, title=f"t{i}")["task_id"] for i in range(5)}

    seen, token, pages = [], None, 0
    while True:
        query = {"limit": "2"}
        if token:
            query["next_token"] = token
        status, data = call(handlers, "list_tasks", user=ALICE, query=query)
        assert status == 200
        assert len(data["tasks"]) <= 2
        seen += [t["task_id"] for t in data["tasks"]]
        pages += 1
        token = data.get("next_token")
        if not token:
            break
    assert set(seen) == ids and len(seen) == 5
    assert pages >= 3


def test_list_rejects_bad_params(handlers):
    assert call(handlers, "list_tasks", user=ALICE, query={"limit": "abc"})[0] == 400
    assert call(handlers, "list_tasks", user=ALICE, query={"limit": "0"})[0] == 400
    assert call(handlers, "list_tasks", user=ALICE, query={"limit": "101"})[0] == 400
    assert call(handlers, "list_tasks", user=ALICE, query={"next_token": "!!garbage"})[0] == 400


def test_list_rejects_token_for_another_user(handlers):
    for i in range(3):
        create(handlers, BOB, title=f"b{i}")
    _, data = call(handlers, "list_tasks", user=BOB, query={"limit": "1"})
    bobs_token = data["next_token"]
    assert call(handlers, "list_tasks", user=ALICE, query={"next_token": bobs_token})[0] == 400
