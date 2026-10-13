from datetime import datetime

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_engine
from app.main import app
from app.models import ActivityLog, Task, TaskStatus, User
from app.repositories import ProjectRepository


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{(tmp_path / 'web.db').as_posix()}")
    get_settings.cache_clear()
    get_engine.cache_clear()
    command.upgrade(Config("alembic.ini"), "head")
    with TestClient(app) as test_client:
        yield test_client
    get_engine().dispose()
    get_engine.cache_clear()
    get_settings.cache_clear()


def test_task_form_actions_and_history(client):
    assert client.get("/", follow_redirects=False).status_code == 303
    assert client.get("/static/css/app.css").status_code == 200
    assert client.get("/static/icons/favicon.svg").status_code == 200
    assert "No tasks here" in client.get("/tasks").text
    assert "Task title" in client.get("/tasks/new").text
    invalid = client.post("/tasks", data={"title": "  "})
    assert invalid.status_code == 422
    assert "Task title is required" in invalid.text

    with Session(get_engine()) as session:
        user = session.scalar(select(User).where(User.username == "local"))
        project = ProjectRepository(session, user.id).add("Thesis")
        session.commit()
        project_id = project.id

    created = client.post(
        "/tasks",
        data={
            "title": "Write <report>",
            "description": "Review & submit",
            "status": "planned",
            "priority": "high",
            "deadline": "2026-10-09T20:00",
            "scheduled_start": "2026-10-08T14:00",
            "scheduled_end": "2026-10-08T16:00",
            "estimated_minutes": "120",
            "actual_minutes": "0",
            "project_id": str(project_id),
            "tags": "thesis, writing",
            "context": "laptop",
        },
        follow_redirects=False,
    )
    assert created.status_code == 303
    detail_url = created.headers["location"]
    detail = client.get(detail_url)
    assert detail.status_code == 200
    assert "Write &lt;report&gt;" in detail.text
    assert "Review &amp; submit" in detail.text
    assert "#thesis" in detail.text
    assert "Thesis" in detail.text
    assert "2026-10-09T20:00" in detail.text
    assert "2026-10-08T14:00" in detail.text
    assert "Write &lt;report&gt;" in client.get("/tasks").text

    task_id = int(detail_url.rsplit("/", 1)[1])
    with Session(get_engine()) as session:
        task = session.get(Task, task_id)
        assert task.deadline == datetime(2026, 10, 9, 14, 30)
        assert task.scheduled_start == datetime(2026, 10, 8, 8, 30)

    edit_page = client.get(f"{detail_url}/edit")
    assert edit_page.status_code == 200
    assert 'value="2026-10-09T20:00"' in edit_page.text
    updated = client.post(
        detail_url,
        data={
            "title": "Write final report",
            "description": "Done carefully",
            "status": "in_progress",
            "priority": "critical",
            "deadline": "2026-10-09T20:00",
            "scheduled_start": "2026-10-08T14:00",
            "scheduled_end": "2026-10-08T16:00",
            "estimated_minutes": "120",
            "actual_minutes": "45",
            "project_id": str(project_id),
            "tags": "thesis, urgent",
            "context": "home",
        },
        follow_redirects=False,
    )
    assert updated.status_code == 303
    assert "Write final report" in client.get(detail_url).text
    assert "#urgent" in client.get(detail_url).text

    subtask = client.post(
        "/tasks",
        data={"title": "Check citations", "parent_task_id": str(task_id)},
        follow_redirects=False,
    )
    assert subtask.status_code == 303
    assert "Check citations" in client.get(detail_url).text

    assert (
        client.post(f"{detail_url}/complete", follow_redirects=False).status_code == 303
    )
    assert "Write final report" not in client.get("/tasks").text
    assert "Write final report" in client.get("/tasks?status=completed").text
    assert (
        client.post(f"{detail_url}/reopen", follow_redirects=False).status_code == 303
    )
    assert (
        client.post(f"{detail_url}/cancel", follow_redirects=False).status_code == 303
    )
    with Session(get_engine()) as session:
        task = session.get(Task, task_id)
        assert task.status == TaskStatus.cancelled
        assert task.cancelled_at is not None
        actions = list(
            session.scalars(
                select(ActivityLog.action).where(ActivityLog.task_id == task_id)
            )
        )
        assert "task_created" in actions
        assert "task_status_changed" in actions
        assert "task_tags_changed" in actions


def test_task_validation_and_missing_records(client):
    assert client.get("/tasks/9999").status_code == 404
    assert client.get("/tasks/9999/edit").status_code == 404
    assert client.post("/tasks/9999/complete").status_code == 404
    assert client.get("/tasks/new?parent_id=9999").status_code == 404
    assert client.get("/tasks?status=unknown").status_code == 400
    response = client.post(
        "/tasks",
        data={"title": "Bad schedule", "scheduled_end": "2026-10-08T16:00"},
    )
    assert response.status_code == 422
    assert "Scheduled end requires scheduled start" in response.text
    response = client.post(
        "/tasks", data={"title": "Bad project", "project_id": "9999"}
    )
    assert response.status_code == 422
    assert "Project does not belong" in response.text
