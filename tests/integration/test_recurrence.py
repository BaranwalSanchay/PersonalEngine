from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_engine
from app.main import app
from app.models import Reminder, Task, TaskStatus, User
from app.services import TaskService
from app.services.recurrence_service import (
    RecurrenceService,
    ensure_upcoming,
    generate_next,
)
from app.services.reminder_service import ReminderService


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv(
        "DATABASE_URL", f"sqlite:///{(tmp_path / 'recurrence.db').as_posix()}"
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


@pytest.mark.parametrize(
    ("kind", "first", "options", "next_date"),
    [
        ("daily", datetime(2026, 10, 8, 10, tzinfo=UTC), {}, (2026, 10, 9)),
        ("weekdays", datetime(2026, 10, 9, 10, tzinfo=UTC), {}, (2026, 10, 12)),
        (
            "selected_weekdays",
            datetime(2026, 10, 5, 10, tzinfo=UTC),
            {"weekdays": ["MO", "WE"]},
            (2026, 10, 7),
        ),
        (
            "every_n_weeks",
            datetime(2026, 10, 5, 10, tzinfo=UTC),
            {"interval": 2},
            (2026, 10, 19),
        ),
        ("monthly", datetime(2026, 1, 31, 10, tzinfo=UTC), {}, (2026, 3, 31)),
        ("yearly", datetime(2024, 2, 29, 10, tzinfo=UTC), {}, (2028, 2, 29)),
    ],
)
def test_fixed_patterns_generate_only_next(client, kind, first, options, next_date):
    with Session(get_engine()) as session:
        user = session.scalar(select(User).where(User.username == "local"))
        task = TaskService(session, user.id).create(f"Repeat {kind}", deadline=first)
        rule = RecurrenceService(session, user.id).create(
            task.id, kind=kind, timezone="UTC", **options
        )
        instances = RecurrenceService(session, user.id).instances(rule.id)
        assert len(instances) == 2
        assert instances[1].deadline.date() == datetime(*next_date).date()
        assert instances[1].recurrence_parent_task_id == task.id
        assert instances[1].source == "recurrence"
        assert generate_next(session, rule) is None
        TaskService(session, user.id).complete(task.id)
        assert len(RecurrenceService(session, user.id).instances(rule.id)) == 2
        TaskService(session, user.id).complete(instances[1].id)
        assert len(RecurrenceService(session, user.id).instances(rule.id)) == 3
        assert (
            len(
                {
                    item.recurrence_occurrence_at
                    for item in RecurrenceService(session, user.id).instances(rule.id)
                }
            )
            == 3
        )


def test_completion_relative_and_relative_reminder_copy(client):
    with Session(get_engine()) as session:
        user = session.scalar(select(User).where(User.username == "local"))
        task = TaskService(session, user.id).create("Clean inbox")
        service = RecurrenceService(session, user.id)
        rule = service.create(
            task.id,
            kind="after_completion",
            timezone="Asia/Kolkata",
            after_completion_days=7,
        )
        assert len(service.instances(rule.id)) == 1
        completed = TaskService(session, user.id).complete(task.id)
        instances = service.instances(rule.id)
        assert len(instances) == 2
        assert instances[1].status == TaskStatus.planned
        assert instances[1].deadline.replace(tzinfo=UTC) == (
            completed.completed_at.replace(tzinfo=UTC) + timedelta(days=7)
        )
        assert generate_next(session, rule) is None

        deadline = datetime(2026, 12, 10, 10, tzinfo=UTC)
        other = TaskService(session, user.id).create("Renew pass", deadline=deadline)
        ReminderService(session, user.id).create(
            title="Renew soon",
            task_id=other.id,
            relative_to="deadline",
            offset_minutes=60,
        )
        fixed = service.create(other.id, kind="daily", timezone="UTC")
        next_task = service.instances(fixed.id)[1]
        copied = session.scalar(
            select(Reminder).where(Reminder.task_id == next_task.id)
        )
        assert copied.title == "Renew soon"
        assert copied.scheduled_at.replace(tzinfo=UTC) == deadline + timedelta(
            days=1, hours=-1
        )


def test_dst_boundary_validation_and_web_controls(client):
    eastern = ZoneInfo("America/New_York")
    first = datetime(2026, 3, 7, 9, tzinfo=eastern)
    with Session(get_engine()) as session:
        user = session.scalar(select(User).where(User.username == "local"))
        task = TaskService(session, user.id).create(
            "Morning routine",
            scheduled_start=first.astimezone(UTC),
            scheduled_end=(first + timedelta(hours=1)).astimezone(UTC),
        )
        task_id = task.id
        rule = RecurrenceService(session, user.id).create(
            task.id,
            kind="daily",
            timezone="America/New_York",
            anchor_kind="scheduled_start",
        )
        next_task = RecurrenceService(session, user.id).instances(rule.id)[1]
        assert (
            next_task.scheduled_start.replace(tzinfo=UTC).astimezone(eastern).hour == 9
        )
        assert next_task.scheduled_start.replace(tzinfo=UTC).hour == 13
        assert next_task.scheduled_end > next_task.scheduled_start
        rule_id = rule.id
        with pytest.raises(ValueError):
            RecurrenceService(session, user.id).create(
                task.id, kind="daily", timezone="UTC"
            )
    page = client.get(f"/tasks/{task_id}/recurrence")
    assert page.status_code == 200
    assert "Occurrences" in page.text
    assert (
        client.post(f"/recurrence/{rule_id}/stop", follow_redirects=False).status_code
        == 303
    )
    with Session(get_engine()) as session:
        user = session.scalar(select(User).where(User.username == "local"))
        service = RecurrenceService(session, user.id)
        assert service.get(rule_id).active is False
        assert generate_next(session, service.get(rule_id)) is None
    assert client.get("/tasks/99999/recurrence").status_code == 404


def test_recurrence_form_creates_series(client):
    task = client.post(
        "/tasks",
        data={"title": "Weekly review", "deadline": "2026-10-12T09:00"},
        follow_redirects=False,
    )
    task_id = int(task.headers["location"].rsplit("/", 1)[1])
    created = client.post(
        f"/tasks/{task_id}/recurrence",
        data={
            "kind": "every_n_weeks",
            "anchor_kind": "deadline",
            "starts_at": "2026-10-12T09:00",
            "interval": "2",
        },
        follow_redirects=False,
    )
    assert created.status_code == 303
    assert "FREQ=WEEKLY;INTERVAL=2" in client.get(created.headers["location"]).text
    with Session(get_engine()) as session:
        assert session.get(Task, task_id).status == TaskStatus.planned
    assert (
        client.post(
            f"/tasks/{task_id}/recurrence",
            data={
                "kind": "daily",
                "starts_at": "2026-10-12T09:00",
            },
        ).status_code
        == 422
    )


def test_scheduler_skips_missed_dates_and_keeps_one_upcoming(client):
    with Session(get_engine()) as session:
        user = session.scalar(select(User).where(User.username == "local"))
        task = TaskService(session, user.id).create(
            "Daily journal", deadline=datetime(2026, 1, 1, 9, tzinfo=UTC)
        )
        rule = RecurrenceService(session, user.id).create(
            task.id, kind="daily", timezone="UTC"
        )
        assert len(RecurrenceService(session, user.id).instances(rule.id)) == 2
        now = datetime(2026, 1, 10, 10, tzinfo=UTC)
        assert ensure_upcoming(session, now=now) == 1
        instances = RecurrenceService(session, user.id).instances(rule.id)
        assert len(instances) == 3
        assert instances[-1].deadline.replace(tzinfo=UTC) == datetime(
            2026, 1, 11, 9, tzinfo=UTC
        )
        assert ensure_upcoming(session, now=now) == 0
        duplicate = Task(
            user_id=user.id,
            title="Duplicate",
            status=TaskStatus.planned,
            recurrence_rule_id=rule.id,
            recurrence_occurrence_at=instances[-1].recurrence_occurrence_at,
        )
        session.add(duplicate)
        with pytest.raises(IntegrityError):
            session.flush()
        session.rollback()


def test_nonexistent_dst_hour_moves_forward(client):
    eastern = ZoneInfo("America/New_York")
    first = datetime(2026, 3, 7, 2, 30, tzinfo=eastern)
    with Session(get_engine()) as session:
        user = session.scalar(select(User).where(User.username == "local"))
        task = TaskService(session, user.id).create(
            "Early routine", deadline=first.astimezone(UTC)
        )
        rule = RecurrenceService(session, user.id).create(
            task.id, kind="daily", timezone="America/New_York"
        )
        next_task = RecurrenceService(session, user.id).instances(rule.id)[1]
        local = next_task.deadline.replace(tzinfo=UTC).astimezone(eastern)
        assert (local.hour, local.minute) == (3, 30)
