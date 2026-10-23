from datetime import UTC, datetime
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_engine
from app.main import app
from app.models import (
    CaptureRecord,
    Event,
    RecurrenceRule,
    Reminder,
    ReminderStatus,
    Task,
    TaskStatus,
)
from app.services.parser_service import parse_capture


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv(
        "DATABASE_URL", f"sqlite:///{(tmp_path / 'capture.db').as_posix()}"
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


def test_parser_fields_and_timezone():
    preview = parse_capture(
        "Finish report Friday 8 PM high priority #work @laptop for 2 hours",
        "Asia/Kolkata",
        datetime(2026, 10, 8, tzinfo=UTC),
    )
    assert preview.title == "Finish report"
    assert preview.priority == "high"
    assert preview.tags == ["work"]
    assert preview.context == "laptop"
    assert preview.estimated_minutes == 120
    assert preview.deadline == datetime(2026, 10, 9, 14, 30, tzinfo=UTC)


@pytest.mark.parametrize(
    ("phrase", "expected"),
    [
        ("today 09:30", datetime(2026, 10, 23, 4, tzinfo=UTC)),
        ("tomorrow 20:00", datetime(2026, 10, 24, 14, 30, tzinfo=UTC)),
        ("tod 09:30", datetime(2026, 10, 23, 4, tzinfo=UTC)),
        ("tom 20:00", datetime(2026, 10, 24, 14, 30, tzinfo=UTC)),
        ("tom at 8 PM", datetime(2026, 10, 24, 14, 30, tzinfo=UTC)),
        ("monday 14:00", datetime(2026, 10, 26, 8, 30, tzinfo=UTC)),
        ("2026-11-05 00:00", datetime(2026, 11, 4, 18, 30, tzinfo=UTC)),
        ("2026-11-05 12:00", datetime(2026, 11, 5, 6, 30, tzinfo=UTC)),
        ("2026-11-05 23:59", datetime(2026, 11, 5, 18, 29, tzinfo=UTC)),
        ("2026-11-05 8 PM", datetime(2026, 11, 5, 14, 30, tzinfo=UTC)),
    ],
)
def test_explicit_and_relative_dates_with_24_hour_time(phrase, expected):
    preview = parse_capture(
        "task: Write report " + phrase,
        "Asia/Kolkata",
        datetime(2026, 10, 23, 6, tzinfo=UTC),
    )
    assert preview.title == "Write report"
    assert preview.deadline == expected
    assert preview.ambiguities == []


@pytest.mark.parametrize("clock", ["24:00", "25:30", "12:60", "0 AM", "13 PM"])
def test_invalid_clock_times_are_rejected(clock):
    with pytest.raises(ValueError, match="time"):
        parse_capture("task: Write report tomorrow " + clock, "Asia/Kolkata")


def test_tom_name_is_preserved_without_a_shorthand_time():
    preview = parse_capture("Call Tom", "Asia/Kolkata")
    assert preview.title == "Call Tom"
    assert preview.deadline is None
    preview = parse_capture("Call Tom tomorrow 20:00", "Asia/Kolkata")
    assert preview.title == "Call Tom"


def test_preview_save_and_undo(client):
    response = client.post(
        "/api/capture", json={"raw_text": "Finish report tomorrow 8 PM #work remind me"}
    )
    assert response.status_code == 200
    preview = response.json()["preview"]
    assert preview["suggested_action"] == "create"
    assert response.json()["created"] is None
    saved = client.post("/api/capture/save", json={"preview": preview}).json()
    with Session(get_engine()) as session:
        task = session.get(Task, saved["id"])
        assert task.status == TaskStatus.inbox
        reminder = session.scalar(select(Reminder).where(Reminder.task_id == task.id))
        assert reminder.status == ReminderStatus.pending
    assert client.post(f"/api/capture/{saved['undo_token']}/undo").status_code == 200
    with Session(get_engine()) as session:
        assert session.get(Task, saved["id"]).status == TaskStatus.cancelled
        assert (
            session.scalar(
                select(Reminder).where(Reminder.task_id == saved["id"])
            ).status
            == ReminderStatus.cancelled
        )
        assert session.scalar(select(CaptureRecord)).undone_at is not None


def test_low_confidence_needs_review(client):
    response = client.post(
        "/api/capture",
        json={"raw_text": "Call professor tomorrow", "auto_create": True},
    )
    assert response.status_code == 200
    assert response.json()["created"]["fallback"] is True
    assert response.json()["preview"]["ambiguities"]
    with Session(get_engine()) as session:
        task = session.get(Task, response.json()["created"]["id"])
        assert task.title == "Call professor tomorrow"
        assert task.deadline is None
        assert task.status == TaskStatus.inbox


def test_reviewed_preview_can_correct_missing_time(client):
    preview = client.post(
        "/api/capture", json={"raw_text": "Call professor tomorrow"}
    ).json()["preview"]
    assert preview["ambiguities"]
    assert (
        client.post("/api/capture/save", json={"preview": preview}).status_code == 422
    )
    preview["deadline"] = "2026-10-10T10:30:00Z"
    saved = client.post(
        "/api/capture/save", json={"preview": preview, "reviewed": True}
    )
    assert saved.status_code == 200
    with Session(get_engine()) as session:
        assert (
            session.get(Task, saved.json()["id"]).deadline.date().isoformat()
            == "2026-10-10"
        )


def test_event_capture_and_undo(client):
    result = client.post(
        "/api/capture",
        json={
            "raw_text": "event: Team review 2026-10-20 3 PM for 45 minutes",
            "auto_create": True,
        },
    )
    assert result.status_code == 200
    created = result.json()["created"]
    assert created["kind"] == "event"
    with Session(get_engine()) as session:
        event = session.get(Event, created["id"])
        assert (event.end_at - event.start_at).total_seconds() == 2700
    assert client.post(f"/api/capture/{created['undo_token']}/undo").status_code == 200
    with Session(get_engine()) as session:
        assert session.get(Event, created["id"]) is None


def test_recurring_capture_undo_stops_all_instances(client):
    result = client.post(
        "/api/capture",
        json={"raw_text": "Review backlog every monday at 9 AM", "auto_create": True},
    )
    assert result.status_code == 200
    created = result.json()["created"]
    with Session(get_engine()) as session:
        rule = session.scalar(select(RecurrenceRule))
        assert rule.active
        assert (
            len(
                session.scalars(
                    select(Task).where(Task.recurrence_rule_id == rule.id)
                ).all()
            )
            == 2
        )
    assert client.post(f"/api/capture/{created['undo_token']}/undo").status_code == 200
    with Session(get_engine()) as session:
        assert not session.scalar(select(RecurrenceRule)).active
        assert all(
            task.status == TaskStatus.cancelled
            for task in session.scalars(select(Task))
        )


def test_offline_replay_is_idempotent_and_conflicts_are_visible(client):
    request_id = str(uuid4())
    body = {
        "raw_text": "Pack lunch tomorrow 8 AM",
        "source": "offline",
        "auto_create": True,
        "request_id": request_id,
    }
    first = client.post("/api/capture", json=body)
    second = client.post("/api/capture", json=body)
    assert first.status_code == second.status_code == 200
    assert first.json()["created"]["id"] == second.json()["created"]["id"]
    assert second.json()["created"]["duplicate"] is True
    changed = client.post(
        "/api/capture", json={**body, "raw_text": "Pack another lunch tomorrow 8 AM"}
    )
    assert changed.status_code == 409
    with Session(get_engine()) as session:
        assert len(session.scalars(select(Task)).all()) == 1
        assert len(session.scalars(select(CaptureRecord)).all()) == 1


def test_reusing_save_id_for_different_review_is_conflict(client):
    preview = client.post(
        "/api/capture", json={"raw_text": "Write summary tomorrow 8 AM"}
    ).json()["preview"]
    request_id = str(uuid4())
    first = client.post(
        "/api/capture/save", json={"preview": preview, "request_id": request_id}
    )
    assert first.status_code == 200
    replay = client.post(
        "/api/capture/save", json={"preview": preview, "request_id": request_id}
    )
    assert replay.json()["duplicate"] is True
    changed = {**preview, "title": "Write different summary"}
    conflict = client.post(
        "/api/capture/save", json={"preview": changed, "request_id": request_id}
    )
    assert conflict.status_code == 409
    with Session(get_engine()) as session:
        assert len(session.scalars(select(Task)).all()) == 1


def test_offline_capture_uses_original_timestamp(client):
    response = client.post(
        "/api/capture",
        json={
            "raw_text": "Send notes tomorrow 8 AM",
            "auto_create": True,
            "request_id": str(uuid4()),
            "captured_at": "2024-01-01T12:00:00Z",
        },
    )
    assert response.status_code == 200
    with Session(get_engine()) as session:
        task = session.get(Task, response.json()["created"]["id"])
        assert task.deadline.date().isoformat() == "2024-01-02"


def test_pwa_assets_are_served(client):
    manifest = client.get("/manifest.webmanifest")
    assert manifest.status_code == 200
    assert manifest.headers["content-type"].startswith("application/manifest+json")
    assert manifest.json()["display"] == "standalone"
    worker = client.get("/sw.js")
    assert worker.status_code == 200
    assert worker.headers["service-worker-allowed"] == "/"
    for size in (192, 512):
        image = client.get(f"/static/icons/icon-{size}.png")
        assert image.status_code == 200
        assert image.content.startswith(b"\x89PNG\r\n\x1a\n")
