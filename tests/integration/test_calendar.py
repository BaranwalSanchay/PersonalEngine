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
from app.models import ActivityLog, Event, Reminder, Task, User
from app.services import TaskService


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv(
        "DATABASE_URL", f"sqlite:///{(tmp_path / 'calendar.db').as_posix()}"
    )
    get_settings.cache_clear()
    get_engine.cache_clear()
    command.upgrade(Config("alembic.ini"), "head")
    with TestClient(app) as test_client:
        yield test_client
    get_engine().dispose()
    get_engine.cache_clear()
    get_settings.cache_clear()


def test_calendar_feed_distinguishes_items_and_filters(client):
    start = datetime(2026, 10, 8, 4, tzinfo=UTC)
    with Session(get_engine()) as session:
        user = session.scalar(select(User).where(User.username == "local"))
        task = TaskService(session, user.id).create(
            "Prepare notes",
            scheduled_start=start,
            scheduled_end=start + timedelta(hours=1),
            deadline=start + timedelta(hours=3),
            tag_names=["study"],
            context="desk",
            priority="high",
        )
        task_id = task.id
        session.add_all(
            [
                Reminder(
                    user_id=user.id,
                    task_id=task.id,
                    title="Start notes",
                    scheduled_at=start - timedelta(minutes=15),
                ),
                Event(
                    user_id=user.id,
                    title="Consultation",
                    start_at=start + timedelta(hours=2),
                    end_at=start + timedelta(hours=3),
                ),
            ]
        )
        session.commit()
    params = {"start": "2026-10-08T00:00:00Z", "end": "2026-10-09T00:00:00Z"}
    response = client.get("/api/calendar/events", params=params)
    assert response.status_code == 200
    items = {item["id"]: item for item in response.json()}
    assert {item["extendedProps"]["kind"] for item in items.values()} == {
        "task",
        "deadline",
        "reminder",
        "event",
    }
    assert items[f"task-{task_id}"]["start"] != items[f"deadline-{task_id}"]["start"]
    assert items[f"task-{task_id}"]["extendedProps"]["url"] == f"/tasks/{task_id}"
    only_tasks = client.get(
        "/api/calendar/events",
        params={
            **params,
            "deadlines": "false",
            "reminders": "false",
            "events": "false",
            "tag": "study",
            "context": "desk",
            "priority": "high",
        },
    ).json()
    assert [item["id"] for item in only_tasks] == [f"task-{task_id}"]
    assert (
        client.get(
            "/api/calendar/events", params={**params, "status": "invalid"}
        ).status_code
        == 422
    )
    calendar_page = client.get("/calendar")
    assert calendar_page.status_code == 200
    assert 'data-initial-kind="event"' in calendar_page.text
    assert '<input name="start" type="datetime-local" required>' in calendar_page.text
    assert '<input name="end" type="datetime-local" required>' in calendar_page.text
    assert client.get("/static/js/fullcalendar.global.min.js").status_code == 200


def test_calendar_schedule_create_and_history(client):
    with Session(get_engine()) as session:
        user = session.scalar(select(User).where(User.username == "local"))
        task = TaskService(session, user.id).create("Move me")
        task_id = task.id
        outsider = User(username="other", display_name="Other", timezone="UTC")
        session.add(outsider)
        session.flush()
        outside_event = Event(
            user_id=outsider.id,
            title="Private meeting",
            start_at=datetime(2026, 10, 9, 4, tzinfo=UTC),
            end_at=datetime(2026, 10, 9, 5, tzinfo=UTC),
        )
        session.add(outside_event)
        session.commit()
        outside_event_id = outside_event.id
    start = "2026-10-09T10:00:00+05:30"
    end = "2026-10-09T11:00:00+05:30"
    assert 'data-title="Move me"' in client.get("/calendar").text
    schedule = client.post(
        f"/api/calendar/tasks/{task_id}/schedule", json={"start": start, "end": end}
    )
    assert schedule.status_code == 200
    assert schedule.json()["start"] == "2026-10-09T04:30:00+00:00"
    assert 'data-title="Move me"' not in client.get("/calendar").text
    assert (
        client.post(
            f"/api/calendar/tasks/{task_id}/schedule", json={"start": end, "end": start}
        ).status_code
        == 422
    )
    assert (
        client.post(f"/tasks/{task_id}/unschedule", follow_redirects=False).status_code
        == 303
    )
    with Session(get_engine()) as session:
        assert session.get(Task, task_id).scheduled_start is None
        actions = list(
            session.scalars(
                select(ActivityLog.action).where(ActivityLog.task_id == task_id)
            )
        )
        assert actions.count("task_scheduled_start_changed") == 2
        assert actions.count("task_scheduled_end_changed") == 2
    created = client.post(
        "/api/calendar/create",
        json={"kind": "event", "title": "Review", "start": start, "end": end},
    )
    assert created.status_code == 201
    assert "Review" in client.get(created.json()["url"]).text
    new_task = client.post(
        "/api/calendar/create",
        json={"kind": "task", "title": "Draft", "start": start, "end": end},
    )
    assert new_task.status_code == 201
    assert "Draft" in client.get(new_task.json()["url"]).text
    assert client.get("/calendar/events/99999").status_code == 404
    assert client.get(f"/calendar/events/{outside_event_id}").status_code == 404
    assert "Private meeting" not in str(
        client.get(
            "/api/calendar/events",
            params={"start": "2026-10-09T00:00:00Z", "end": "2026-10-10T00:00:00Z"},
        ).json()
    )
    assert (
        client.post(
            "/api/calendar/create",
            json={"kind": "event", "title": " ", "start": start, "end": end},
        ).status_code
        == 422
    )
