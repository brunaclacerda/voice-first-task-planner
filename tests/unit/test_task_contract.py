from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.tasks.service import TaskService
from app.users.auth import get_current_user


@pytest.fixture
def api():
    user = SimpleNamespace(id=uuid4(), timezone=None)
    task = dict(
        id=uuid4(),
        list_id=uuid4(),
        parent_task_id=None,
        title="Task",
        description=None,
        status="pending",
        planned_start_date=None,
        planned_end_date=None,
        due_date=None,
        created_at=datetime.now(timezone.utc),
        last_edited_at=None,
        completed_at=None,
        created_by="user",
    )
    service = SimpleNamespace(
        list_tasks=AsyncMock(return_value=[task]),
        get_task=AsyncMock(return_value=task),
        create_task=AsyncMock(return_value=task),
        update_task=AsyncMock(return_value=task),
        delete_task=AsyncMock(),
    )
    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[TaskService] = lambda: service
    yield TestClient(app), user, task, service
    app.dependency_overrides.clear()


def test_list_and_detail_contract(api):
    client, user, task, service = api
    response = client.get(
        "/tasks", params={"list_id": str(task["list_id"]), "status": "pending"}
    )
    assert response.status_code == 200
    assert response.json()[0]["id"] == str(task["id"])
    service.list_tasks.assert_awaited_once_with(user, task["list_id"], "pending")
    response = client.get(f"/tasks/{task['id']}")
    assert response.status_code == 200
    assert response.json()["title"] == "Task"
    assert client.get("/tasks/").status_code == 404


def test_create_update_delete_contract(api):
    client, user, task, service = api
    assert client.post("/tasks", json={"title": "  Task  "}).status_code == 201
    assert service.create_task.await_args.args[0].title == "Task"
    assert (
        client.patch(f"/tasks/{task['id']}", json={"description": None}).status_code
        == 200
    )
    assert service.update_task.await_args.args[2].model_dump(exclude_unset=True) == {
        "description": None
    }
    response = client.delete(f"/tasks/{task['id']}")
    assert response.status_code == 204 and not response.content
    service.delete_task.assert_awaited_once_with(user, task["id"])


@pytest.mark.parametrize(
    "method,path,payload",
    [
        ("post", "/tasks", {}),
        ("post", "/tasks", {"title": "   "}),
        ("post", "/tasks", {"title": "x" * 201}),
        ("post", "/tasks", {"title": "ok", "id": str(uuid4())}),
        ("post", "/tasks", {"title": "ok", "description": "x" * 1001}),
        ("patch", f"/tasks/{uuid4()}", {}),
        ("patch", f"/tasks/{uuid4()}", {"title": None}),
        ("patch", f"/tasks/{uuid4()}", {"status": "unknown"}),
    ],
)
def test_invalid_body_returns_validation_envelope(api, method, path, payload):
    response = getattr(api[0], method)(path, json=payload)
    assert response.status_code == 422
    assert response.json()["status"] == 422
    assert response.json()["message"] == "Request validation failed."
    assert response.json()["errors"]


@pytest.mark.parametrize(
    "path", ["/tasks/not-a-uuid", "/tasks?list_id=bad", "/tasks?status=bad"]
)
def test_invalid_query_or_path(api, path):
    assert api[0].get(path).status_code == 422
