from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_engine
from app.main import app
from app.models import Event, Reminder, Task, TaskStatus, User
from app.services import TaskService
from app.services.planning_views import today_sections, upcoming_groups
from app.services.project_service import ProjectService


def test_priority_suggestions_show_reasons_without_changing_manual_value(client):
    with Session(get_engine()) as session:
        user = session.scalar(select(User).where(User.username == "local"))
        service = TaskService(session, user.id)
        urgent = service.create(
            "Urgent low manual",
            priority="low",
            deadline=datetime.now(UTC) + timedelta(hours=2),
            estimated_minutes=180,
        )
        service.create("Blocked critical", priority="critical", status="blocked")
        urgent_id = urgent.id
    today = client.get("/today")
    assert today.status_code == 200
    assert "Suggested next" in today.text
    assert "Urgent low manual" in today.text
    assert "Due within 24 hours" in today.text
    detail = client.get(f"/tasks/{urgent_id}")
    assert "Suggested priority score: 50" in detail.text
    assert "manual low priority stays unchanged" in detail.text
    with Session(get_engine()) as session:
        assert session.get(Task, urgent_id).manual_priority.value == "low"


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv(
        "DATABASE_URL", f"sqlite:///{(tmp_path / 'stage3.db').as_posix()}"
    )
    get_settings.cache_clear()
    get_engine.cache_clear()
    command.upgrade(Config("alembic.ini"), "head")
    with TestClient(app) as test_client:
        yield test_client
    get_engine().dispose()
    get_engine.cache_clear()
    get_settings.cache_clear()


def test_project_crud_archive_and_dashboard(client):
    assert client.get("/projects").status_code == 200
    assert "No projects yet" in client.get("/projects").text
    bad = client.post("/projects", data={"name": " ", "status": "active"})
    assert bad.status_code == 422
    assert "Project name is required" in bad.text
    created = client.post(
        "/projects",
        data={
            "name": "Thesis",
            "description": "Research work",
            "status": "active",
            "accent_color": "#3344aa",
            "start_date": "2026-10-01",
            "target_date": "2026-12-01",
        },
        follow_redirects=False,
    )
    assert created.status_code == 303
    project_url = created.headers["location"]
    project_id = int(project_url.rsplit("/", 1)[1])
    assert "Thesis" in client.get("/projects").text
    assert "Research work" in client.get(project_url).text
    assert (
        client.post(
            "/projects", data={"name": "Thesis", "status": "active"}
        ).status_code
        == 422
    )

    with Session(get_engine()) as session:
        user = session.scalar(select(User).where(User.username == "local"))
        service = TaskService(session, user.id)
        past = datetime.now(UTC) - timedelta(days=2)
        first = service.create("Finish draft", project_id=project_id, deadline=past)
        done = service.create("Read papers", project_id=project_id)
        service.complete(done.id)
        summary = ProjectService(session, user.id).summary(
            ProjectService(session, user.id).require(project_id)
        )
        assert summary["percent"] == 50
        assert summary["overdue"] == 1
        assert summary["next_task"].id == first.id

    detail = client.get(project_url)
    assert "50%" in detail.text
    assert "Finish draft" in detail.text
    assert "Read papers" in detail.text
    assert client.get(f"{project_url}/edit").status_code == 200
    updated = client.post(
        project_url,
        data={
            "name": "Thesis revised",
            "description": "Updated",
            "status": "paused",
            "accent_color": "#3344aa",
            "start_date": "2026-10-01",
            "target_date": "2026-12-01",
        },
        follow_redirects=False,
    )
    assert updated.status_code == 303
    assert "Thesis revised" in client.get(project_url).text
    assert client.post(f"{project_url}/delete").status_code == 422
    assert (
        client.post(f"{project_url}/archive", follow_redirects=False).status_code == 303
    )
    assert "Archived" in client.get(project_url).text
    assert "Archived" in client.get("/projects").text
    assert (
        client.post(f"{project_url}/restore", follow_redirects=False).status_code == 303
    )
    assert client.get("/projects/9999").status_code == 404

    empty = client.post(
        "/projects",
        data={"name": "Empty", "status": "active"},
        follow_redirects=False,
    )
    assert (
        client.post(
            f"{empty.headers['location']}/delete", follow_redirects=False
        ).status_code
        == 303
    )
    assert "Empty" not in client.get("/projects").text


def test_inbox_organize_and_convert(client):
    assert "Inbox clear" in client.get("/inbox").text
    local_now = datetime.now(UTC).astimezone(ZoneInfo("Asia/Kolkata"))
    reminder_time = (local_now + timedelta(days=5)).strftime("%Y-%m-%dT09:00")
    event_day = (local_now + timedelta(days=6)).strftime("%Y-%m-%d")
    project = client.post(
        "/projects",
        data={"name": "Study", "status": "active"},
        follow_redirects=False,
    )
    project_id = int(project.headers["location"].rsplit("/", 1)[1])
    first = client.post("/tasks", data={"title": "Plan study"}, follow_redirects=False)
    first_id = int(first.headers["location"].rsplit("/", 1)[1])
    assert "Plan study" in client.get("/inbox").text
    organized = client.post(
        f"/inbox/{first_id}/organize",
        data={
            "project_id": str(project_id),
            "tags": "study, urgent",
            "context": "laptop",
            "deadline": "2026-10-12T18:00",
            "scheduled_start": "2026-10-10T10:00",
            "scheduled_end": "2026-10-10T11:00",
        },
        follow_redirects=False,
    )
    assert organized.status_code == 303
    assert "Plan study" not in client.get("/inbox").text
    assert "#urgent" in client.get(f"/tasks/{first_id}").text
    with Session(get_engine()) as session:
        assert session.get(Task, first_id).project_id == project_id

    reminder_task = client.post(
        "/tasks", data={"title": "Call professor"}, follow_redirects=False
    )
    reminder_id = int(reminder_task.headers["location"].rsplit("/", 1)[1])
    invalid = client.post(f"/inbox/{reminder_id}/convert/reminder", data={})
    assert invalid.status_code == 422
    converted = client.post(
        f"/inbox/{reminder_id}/convert/reminder",
        data={"scheduled_at": reminder_time},
        follow_redirects=False,
    )
    assert converted.status_code == 303
    assert "Call professor" in client.get("/upcoming").text
    with Session(get_engine()) as session:
        assert session.scalar(select(Reminder).where(Reminder.task_id == reminder_id))
        assert session.get(Task, reminder_id).status == TaskStatus.planned

    event_task = client.post(
        "/tasks", data={"title": "Workshop"}, follow_redirects=False
    )
    event_id = int(event_task.headers["location"].rsplit("/", 1)[1])
    converted = client.post(
        f"/inbox/{event_id}/convert/event",
        data={"start_at": f"{event_day}T10:00", "end_at": f"{event_day}T11:00"},
        follow_redirects=False,
    )
    assert converted.status_code == 303
    assert "Workshop" in client.get("/upcoming").text
    with Session(get_engine()) as session:
        assert session.scalar(select(Event).where(Event.title == "Workshop"))
        assert session.get(Task, event_id).status == TaskStatus.cancelled

    archived = client.post(
        "/tasks", data={"title": "Discard this"}, follow_redirects=False
    )
    archived_id = int(archived.headers["location"].rsplit("/", 1)[1])
    assert (
        client.post(
            f"/inbox/{archived_id}/convert/archive", follow_redirects=False
        ).status_code
        == 303
    )
    assert client.post(f"/inbox/{first_id}/convert/task").status_code == 404


def test_today_and_upcoming_grouping(client):
    now = datetime(2026, 10, 8, 6, 30, tzinfo=UTC)  # noon in Asia/Kolkata
    with Session(get_engine()) as session:
        user = session.scalar(select(User).where(User.username == "local"))
        service = TaskService(session, user.id)
        service.create(
            "Working now",
            status="in_progress",
            scheduled_start=now - timedelta(hours=1),
            scheduled_end=now + timedelta(hours=1),
        )
        service.create(
            "Due today",
            priority="high",
            deadline=now + timedelta(hours=4),
            estimated_minutes=20,
        )
        service.create("Overdue", deadline=now - timedelta(days=1))
        service.create("Tomorrow", deadline=now + timedelta(days=1))
        service.create("Next week", deadline=now + timedelta(days=9))
        service.create("Later", deadline=now + timedelta(days=20))
        service.create("Waiting", status="waiting")
        session.add(
            Event(
                user_id=user.id,
                title="Meeting today",
                start_at=now + timedelta(hours=1),
                end_at=now + timedelta(hours=2),
            )
        )
        session.commit()
        sections = today_sections(session, user.id, user.timezone, now)
        assert [task.title for task in sections["now"]] == ["Working now"]
        assert "Due today" in [task.title for task in sections["due_today"]]
        assert "Overdue" in [task.title for task in sections["overdue"]]
        assert "Due today" in [task.title for task in sections["quick_wins"]]
        assert "Waiting" in [task.title for task in sections["waiting_blocked"]]
        assert "Meeting today" in [event.title for event in sections["calendar_events"]]
        groups = upcoming_groups(session, user.id, user.timezone, now)
        assert "Tomorrow" in [item.title for item in groups["Tomorrow"]]
        assert "Next week" in [item.title for item in groups["Next week"]]
        assert "Later" in [item.title for item in groups["Later"]]
    assert client.get("/today").status_code == 200
    assert client.get("/upcoming").status_code == 200
