from datetime import UTC, datetime, timedelta

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_engine
from app.main import app
from app.models import Event, Project, Reminder, Tag, Task, TaskList, User
from app.services import TaskService


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv(
        "DATABASE_URL", f"sqlite:///{(tmp_path / 'workspace-features.db').as_posix()}"
    )
    monkeypatch.setenv("ENABLE_REMINDER_SCHEDULER", "false")
    monkeypatch.setenv("ENABLE_RECURRENCE_SCHEDULER", "false")
    get_settings.cache_clear()
    get_engine.cache_clear()
    command.upgrade(Config("alembic.ini"), "head")
    with TestClient(app) as test_client:
        yield test_client
    get_engine().dispose()
    get_engine.cache_clear()
    get_settings.cache_clear()


def test_tag_tiles_task_lists_and_overview_completion(client):
    assert (
        client.post(
            "/tags",
            data={"name": "Research", "accent_color": "#1199aa"},
            follow_redirects=False,
        ).status_code
        == 303
    )
    with Session(get_engine()) as session:
        user = session.scalar(select(User).where(User.username == "local"))
        tag = session.scalar(select(Tag).where(Tag.user_id == user.id))
        assert tag.name == "research"
        tag_id = tag.id

    created_list = client.post(
        "/lists",
        data={"name": "Study queue", "accent_color": "#a044cc", "pinned": "on"},
        follow_redirects=False,
    )
    assert created_list.status_code == 303
    list_id = int(created_list.headers["location"].rsplit("/", 1)[1])
    assert "Study queue" in client.get(f"/lists/{list_id}").text

    created_task = client.post(
        "/tasks",
        data={
            "title": "Read chapter",
            "task_list_id": str(list_id),
            "tag_ids": str(tag_id),
            "pinned": "on",
            "accent_color": "#557799",
        },
        follow_redirects=False,
    )
    assert created_task.status_code == 303
    task_id = int(created_task.headers["location"].rsplit("/", 1)[1])
    overview = client.get("/tasks")
    assert "Study queue" in overview.text
    assert "Read chapter" in overview.text
    assert f'data-task-completion="{task_id}"' in overview.text
    assert "#research" in overview.text
    assert f'value="{tag_id}" checked' in client.get(f"/tasks/{task_id}/edit").text

    completed = client.post(
        f"/api/tasks/{task_id}/completion", json={"completed": True}
    )
    assert completed.status_code == 200
    assert completed.json()["completed"] is True
    with Session(get_engine()) as session:
        task = session.get(Task, task_id)
        assert task.pinned
        assert task.accent_color == "#557799"
        assert task.task_list_id == list_id

    assert (
        client.post(
            f"/tags/{tag_id}",
            data={
                "name": "reading",
                "accent_color": "#22aa77",
            },
            follow_redirects=False,
        ).status_code
        == 303
    )
    assert "reading" in client.get("/tags").text
    assert (
        client.post(f"/lists/{list_id}/delete", follow_redirects=False).status_code
        == 303
    )
    with Session(get_engine()) as session:
        task = session.get(Task, task_id)
        assert task.task_list_id is None
        assert task.status.value == "completed"
        assert session.get(TaskList, list_id) is None

    assert (
        client.post(f"/tags/{tag_id}/delete", follow_redirects=False).status_code == 303
    )
    with Session(get_engine()) as session:
        task = session.get(Task, task_id)
        assert task.tags == []


def test_calendar_quick_add_projects_editor_duplicate_and_reminders(client):
    response = client.post(
        "/projects",
        data={"name": "Portfolio", "accent_color": "#336699"},
        follow_redirects=False,
    )
    assert response.status_code == 303
    project_id = int(response.headers["location"].rsplit("/", 1)[1])
    assert "Portfolio" in client.get("/quick-add").text
    assert (
        f"/calendar?project_id={project_id}&amp;kind=event"
        in client.get(response.headers["location"]).text
    )

    start = datetime(2026, 10, 9, 10, tzinfo=UTC)
    end = start + timedelta(hours=1)
    created = client.post(
        "/api/calendar/create",
        json={
            "kind": "event",
            "title": "Portfolio review",
            "start": start.isoformat(),
            "end": end.isoformat(),
            "project_id": project_id,
            "accent_color": "#aa5533",
        },
    )
    assert created.status_code == 201
    event_id = int(created.json()["url"].rsplit("/", 1)[1])
    item = client.get(f"/api/calendar/items/event/{event_id}")
    assert item.status_code == 200
    assert item.json()["project_id"] == project_id
    changed = client.post(
        f"/api/calendar/items/event/{event_id}/edit",
        json={
            "title": "Portfolio review updated",
            "start": (start + timedelta(hours=1)).isoformat(),
            "end": (end + timedelta(hours=1)).isoformat(),
            "project_id": project_id,
            "accent_color": "#aa5533",
        },
    )
    assert changed.status_code == 200
    duplicate = client.post(f"/api/calendar/items/event/{event_id}/duplicate")
    assert duplicate.status_code == 201
    assert "Portfolio review updated (copy)" in client.get(duplicate.json()["url"]).text

    with Session(get_engine()) as session:
        user = session.scalar(select(User).where(User.username == "local"))
        task = TaskService(session, user.id).create(
            "Project task",
            project_id=project_id,
            deadline=start,
            scheduled_start=start,
            scheduled_end=end,
        )
        task_id = task.id
        reminder = Reminder(
            user_id=user.id,
            task_id=task.id,
            title="Start project task",
            scheduled_at=start - timedelta(minutes=5),
        )
        session.add(reminder)
        session.commit()
        reminder_id = reminder.id

    project_page = client.get(response.headers["location"])
    assert "Project task" in project_page.text
    assert "Portfolio review updated" in project_page.text
    assert "Start project task" in project_page.text
    assert "Add event" in project_page.text
    assert client.get(f"/api/calendar/items/deadline/{task_id}").status_code == 200
    assert client.get(f"/api/calendar/items/reminder/{reminder_id}").status_code == 200
    assert f'data-reminder-completion="{reminder_id}"' in client.get("/reminders").text
    done = client.post(f"/api/reminders/{reminder_id}/complete")
    assert done.status_code == 200
    assert done.json()["status"] == "acknowledged"

    assert (
        client.post(f"/api/calendar/items/event/{event_id}/delete").status_code == 200
    )
    with Session(get_engine()) as session:
        event = session.get(Event, event_id)
        assert event.sync_status == "deleted"
        assert session.get(Project, project_id).events
