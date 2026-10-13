from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from icalendar import Calendar
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_engine
from app.main import app
from app.models import ActivityLog, Event, User
from app.services import TaskService

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "basic_calendar.ics"


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{(tmp_path / 'ics.db').as_posix()}")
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


def upload(client, payload=FIXTURE.read_bytes()):
    return client.post(
        "/calendar/ics/import",
        files={"file": ("research.ics", payload, "text/calendar")},
    )


def test_import_reimport_update_and_all_day_timezone(client):
    first = upload(client)
    assert first.status_code == 200
    assert "2 added" in first.text
    assert "1 skipped" in first.text
    with Session(get_engine()) as session:
        events = list(session.scalars(select(Event).order_by(Event.id)))
        assert len(events) == 2
        meeting = next(event for event in events if event.title == "Professor meeting")
        assert meeting.start_at == datetime(2026, 10, 9, 4, 30)
        assert meeting.external_provider == "ics"
        assert meeting.external_id == "meeting-1@example.test"
        assert meeting.calendar_name == "Research"
        assert meeting.location == "Campus"
        all_day = next(event for event in events if event.all_day)
        assert all_day.end_at - all_day.start_at == timedelta(days=2)
    feed = client.get(
        "/api/calendar/events",
        params={"start": "2026-10-09T00:00:00Z", "end": "2026-10-13T00:00:00Z"},
    ).json()
    all_day_item = next(item for item in feed if item["allDay"])
    assert all_day_item["start"] == "2026-10-10"
    assert all_day_item["end"] == "2026-10-12"
    again = upload(client)
    assert "2 unchanged" in again.text
    changed = upload(
        client, FIXTURE.read_bytes().replace(b"Professor meeting", b"Professor review")
    )
    assert "1 updated" in changed.text
    with Session(get_engine()) as session:
        assert len(session.scalars(select(Event)).all()) == 2
        assert (
            session.scalar(
                select(Event).where(Event.external_id == "meeting-1@example.test")
            ).title
            == "Professor review"
        )
        actions = session.scalars(select(ActivityLog.action)).all()
        assert actions.count("ics_event_imported") == 2
        assert actions.count("ics_event_updated") == 1


def test_export_events_and_optional_tasks(client):
    upload(client)
    with Session(get_engine()) as session:
        user = session.scalar(select(User).where(User.username == "local"))
        TaskService(session, user.id).create(
            "Write report",
            scheduled_start=datetime(2026, 10, 8, 10, tzinfo=UTC),
            deadline=datetime(2026, 10, 12, 18, tzinfo=UTC),
            priority="high",
            tag_names=["research"],
        )
    events_only = client.get("/calendar/ics/export")
    assert events_only.status_code == 200
    assert events_only.headers["content-type"].startswith("text/calendar")
    calendar = Calendar.from_ical(events_only.content)
    assert len(calendar.walk("VEVENT")) == 2
    assert not calendar.walk("VTODO")
    all_day = next(
        event
        for event in calendar.walk("VEVENT")
        if event.get("SUMMARY") == "Conference break"
    )
    assert all_day.decoded("DTSTART").isoformat() == "2026-10-10"
    with_tasks = Calendar.from_ical(
        client.get("/calendar/ics/export?include_tasks=true").content
    )
    todos = with_tasks.walk("VTODO")
    assert len(todos) == 1
    assert todos[0].decoded("DTSTART") != todos[0].decoded("DUE")
    assert todos[0].get("SUMMARY") == "Write report"
    assert int(todos[0].get("PRIORITY")) == 3
    assert "research" in [str(cat) for cat in todos[0].get("CATEGORIES").cats]
    reimport = upload(client, events_only.content)
    assert "2 unchanged" in reimport.text
    with Session(get_engine()) as session:
        assert len(session.scalars(select(Event)).all()) == 2


def test_invalid_and_oversize_imports_leave_database_empty(client):
    invalid = upload(client, b"not calendar")
    assert invalid.status_code == 422
    assert "valid iCalendar" in invalid.text or "iCalendar document" in invalid.text
    oversize = upload(client, b"x" * (5 * 1024 * 1024 + 1))
    assert oversize.status_code == 413
    wrong_extension = client.post(
        "/calendar/ics/import",
        files={"file": ("notes.txt", FIXTURE.read_bytes(), "text/plain")},
    )
    assert wrong_extension.status_code == 422
    with Session(get_engine()) as session:
        assert session.scalar(select(Event)) is None
