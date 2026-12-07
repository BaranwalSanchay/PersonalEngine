from datetime import UTC, datetime, timedelta

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_engine
from app.jobs.reminder_job import poll_due_reminders
from app.jobs.scheduler import start_scheduler
from app.main import app
from app.models import Event, Reminder, ReminderDelivery, ReminderStatus, User
from app.services import TaskService
from app.services.reminder_service import (
    MAX_DELIVERY_ATTEMPTS,
    ReminderService,
    claim_next,
    process_due,
)


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("ENABLE_TELEGRAM", "false")
    monkeypatch.setenv(
        "DATABASE_URL", f"sqlite:///{(tmp_path / 'reminders.db').as_posix()}"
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


def test_reminder_crud_relative_timing_and_ownership(client):
    base = datetime(2026, 11, 10, 12, tzinfo=UTC)
    with Session(get_engine()) as session:
        user = session.scalar(select(User).where(User.username == "local"))
        task = TaskService(session, user.id).create("Submit report", deadline=base)
        event = Event(
            user_id=user.id,
            title="Review meeting",
            start_at=base,
            end_at=base + timedelta(hours=1),
        )
        session.add(event)
        session.commit()
        task_id, event_id = task.id, event.id
        service = ReminderService(session, user.id)
        first = service.create(
            title="Day before",
            task_id=task_id,
            relative_to="deadline",
            offset_minutes=1440,
        )
        second = service.create(
            title="Hour before",
            task_id=task_id,
            relative_to="deadline",
            offset_minutes=60,
            channel="browser",
        )
        meeting = service.create(
            title="Prepare meeting",
            event_id=event_id,
            relative_to="start_at",
            offset_minutes=30,
        )
        first_id, second_id, meeting_id = first.id, second.id, meeting.id
        assert first.scheduled_at.replace(tzinfo=UTC) == base - timedelta(days=1)
        assert meeting.scheduled_at.replace(tzinfo=UTC) == base - timedelta(minutes=30)
        with pytest.raises(ValueError):
            service.create(
                title="Invalid", task_id=task_id, event_id=event_id, scheduled_at=base
            )
        with pytest.raises(ValueError):
            service.create(
                title="Invalid",
                task_id=task_id,
                relative_to="start_at",
                offset_minutes=5,
            )
        TaskService(session, user.id).update(task_id, deadline=base + timedelta(days=1))
        session.refresh(first)
        session.refresh(second)
        assert first.scheduled_at.replace(tzinfo=UTC) == base
        assert second.scheduled_at.replace(tzinfo=UTC) == base + timedelta(hours=23)
        other = User(username="other", display_name="Other", timezone="UTC")
        session.add(other)
        session.commit()
        assert ReminderService(session, other.id).get(first_id) is None
        with pytest.raises(ValueError):
            ReminderService(session, other.id).create(
                title="Stolen", task_id=task_id, scheduled_at=base
            )
    assert "Day before" in client.get("/reminders").text
    assert client.get(f"/reminders/{first_id}").status_code == 200
    assert client.get(f"/reminders/{meeting_id}").status_code == 200
    assert (
        client.get("/reminders/new", params={"event_id": event_id}).status_code == 200
    )
    created = client.post(
        "/reminders",
        data={
            "title": "At deadline",
            "task_id": str(task_id),
            "relative_to": "deadline",
            "offset_minutes": "0",
            "channel": "in_app",
        },
        follow_redirects=False,
    )
    assert created.status_code == 303
    assert "At deadline" in client.get(created.headers["location"]).text
    assert (
        client.post(
            "/reminders",
            data={
                "title": "Broken",
                "task_id": str(task_id),
                "event_id": str(event_id),
                "scheduled_at": "2026-11-10T12:00",
            },
        ).status_code
        == 422
    )
    updated = client.post(
        f"/reminders/{second_id}",
        data={
            "title": "Earlier",
            "relative_to": "deadline",
            "offset_minutes": "120",
            "channel": "browser",
        },
        follow_redirects=False,
    )
    assert updated.status_code == 303
    assert (
        client.post(f"/reminders/{first_id}/cancel", follow_redirects=False).status_code
        == 303
    )
    assert client.get("/reminders/99999").status_code == 404


def test_claim_retry_delivery_notifications_and_actions(client):
    now = datetime.now(UTC)
    with Session(get_engine()) as session:
        user = session.scalar(select(User).where(User.username == "local"))
        task = TaskService(session, user.id).create("Pay bill")
        task_id = task.id
        service = ReminderService(session, user.id)
        item = service.create(
            title="Pay now",
            task_id=task.id,
            scheduled_at=now - timedelta(minutes=1),
            channel="browser",
        )
        item_id = item.id
        claimed = claim_next(session, now)
        assert claimed.id == item_id
        assert claim_next(session, now) is None
        with Session(get_engine()) as competing:
            assert claim_next(competing, now) is None
        # An abandoned claim becomes eligible after the lease expires.
        assert claim_next(session, now + timedelta(minutes=6)).id == item_id
        assert process_due(session, now=now + timedelta(minutes=12)) == 1
        assert (
            item.status == ReminderStatus.sent
            or session.get(Reminder, item_id).status == ReminderStatus.sent
        )
        assert (
            session.scalar(
                select(ReminderDelivery).where(ReminderDelivery.reminder_id == item_id)
            ).outcome
            == "sent"
        )
    response = client.get("/api/notifications")
    assert response.status_code == 200
    assert response.json()[0]["title"] == "Pay now"
    assert response.json()[0]["browser"] is True
    assert client.post(f"/api/notifications/{item_id}/ack").status_code == 200
    assert client.get("/api/notifications").json() == []
    assert client.post(f"/api/notifications/{item_id}/ack").status_code == 422

    with Session(get_engine()) as session:
        user = session.scalar(select(User).where(User.username == "local"))
        service = ReminderService(session, user.id)
        failed = service.create(
            title="Retry me", task_id=task_id, scheduled_at=now - timedelta(minutes=1)
        )
        failed_id = failed.id
        calls = []

        def broken(_reminder):
            calls.append(1)
            raise RuntimeError("temporary outage")

        for minute in (0, 2, 5):
            assert (
                process_due(
                    session,
                    now=now + timedelta(minutes=minute),
                    notifier=broken,
                    escalate_on_failure=True,
                )
                == 1
            )
        session.refresh(failed)
        assert len(calls) == MAX_DELIVERY_ATTEMPTS
        assert failed.status == ReminderStatus.failed
        assert failed.retry_count == MAX_DELIVERY_ATTEMPTS
        assert failed.escalation_level == 1
        assert any(
            item["title"] == "Retry me" and item["status"] == "failed"
            for item in client.get("/api/notifications").json()
        )
        assert (
            len(
                list(
                    session.scalars(
                        select(ReminderDelivery).where(
                            ReminderDelivery.reminder_id == failed_id
                        )
                    )
                )
            )
            == MAX_DELIVERY_ATTEMPTS
        )
        assert process_due(session, now=now + timedelta(hours=1), notifier=broken) == 0
        service.snooze(failed_id, now + timedelta(days=1))
        assert failed.status == ReminderStatus.snoozed
        service.cancel(failed_id)
        assert failed.status == ReminderStatus.cancelled


def test_scheduler_has_one_periodic_job(client, monkeypatch):
    with Session(get_engine()) as session:
        user = session.scalar(select(User).where(User.username == "local"))
        task = TaskService(session, user.id).create("Scheduled poll")
        reminder = ReminderService(session, user.id).create(
            title="Poll me",
            task_id=task.id,
            scheduled_at=datetime.now(UTC) - timedelta(minutes=1),
        )
        reminder_id = reminder.id
    assert poll_due_reminders() == 1
    assert poll_due_reminders() == 0
    with Session(get_engine()) as session:
        assert session.get(Reminder, reminder_id).status == ReminderStatus.sent
    monkeypatch.setenv("ENABLE_REMINDER_SCHEDULER", "true")
    monkeypatch.setenv("ENABLE_RECURRENCE_SCHEDULER", "true")
    get_settings.cache_clear()
    scheduler = start_scheduler()
    try:
        jobs = scheduler.get_jobs()
        assert {job.id for job in jobs} == {"due_reminders", "fixed_recurrence"}
        assert all(job.max_instances == 1 for job in jobs)
    finally:
        scheduler.shutdown(wait=False)
        get_settings.cache_clear()
