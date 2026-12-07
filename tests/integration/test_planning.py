"""Daily plan review and explicit task moves."""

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
from app.models import ActivityLog, Event, Task, User
from app.services import TaskService
from app.services.scheduling_service import (
    fingerprint,
    first_free,
    local_boundary,
    next_slot,
    propose_day,
)


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{(tmp_path / 'plan.db').as_posix()}")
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


def future_day(user):
    return (
        (datetime.now(UTC) + timedelta(days=3))
        .astimezone(ZoneInfo(user.timezone))
        .date()
    )


def test_plan_respects_events_scheduled_work_and_requires_approval(client):
    with Session(get_engine()) as session:
        user = session.scalar(select(User).where(User.username == "local"))
        day = future_day(user)
        morning = local_boundary(
            day, datetime.min.time().replace(hour=9), user.timezone
        )
        service = TaskService(session, user.id)
        service.create(
            "Already planned",
            scheduled_start=morning + timedelta(hours=1),
            scheduled_end=morning + timedelta(hours=2),
        )
        first = service.create(
            "Write report",
            priority="high",
            estimated_minutes=60,
            deadline=morning + timedelta(days=2),
        )
        second = service.create("Quick call", estimated_minutes=30)
        session.add(
            Event(
                user_id=user.id,
                title="Meeting",
                start_at=morning,
                end_at=morning + timedelta(hours=1),
            )
        )
        session.commit()
        proposed = propose_day(session, user, day)
        assert len(proposed) == 2
        assert proposed[0].start == morning + timedelta(hours=2)
        assert proposed[1].start == morning + timedelta(hours=3)
        assert first.deadline is not None
        stamp = fingerprint(user.id, day, proposed)
        first_id, second_id = first.id, second.id
    preview = client.get("/plan", params={"day": day.isoformat()})
    assert preview.status_code == 200
    assert "Write report" in preview.text
    with Session(get_engine()) as session:
        assert session.get(Task, first_id).scheduled_start is None
    stale = client.post(
        "/plan/apply",
        data={
            "day": day.isoformat(),
            "plan_fingerprint": "stale",
            "selected": first_id,
        },
    )
    assert stale.status_code == 409
    approved = client.post(
        "/plan/apply",
        data={
            "day": day.isoformat(),
            "plan_fingerprint": stamp,
            "selected": [first_id, second_id],
        },
        follow_redirects=False,
    )
    assert approved.status_code == 303
    with Session(get_engine()) as session:
        saved = session.get(Task, first_id)
        assert saved.scheduled_start.replace(tzinfo=UTC) == morning + timedelta(hours=2)
        assert saved.deadline is not None
        assert session.get(Task, second_id).scheduled_start.replace(
            tzinfo=UTC
        ) == morning + timedelta(hours=3)
        actions = session.scalars(
            select(ActivityLog.action).where(ActivityLog.task_id == first_id)
        ).all()
        assert "task_scheduled_start_changed" in actions


def test_working_hours_and_next_slot_moves(client):
    assert (
        client.post("/plan/hours", data={"start": "18:00", "end": "09:00"}).status_code
        == 422
    )
    saved = client.post(
        "/plan/hours", data={"start": "10:00", "end": "16:00"}, follow_redirects=False
    )
    assert saved.status_code == 303
    with Session(get_engine()) as session:
        user = session.scalar(select(User).where(User.username == "local"))
        assert user.working_hours_start.hour == 10
        day = datetime.now(ZoneInfo(user.timezone)).date() + timedelta(days=1)
        start = local_boundary(day, user.working_hours_start, user.timezone)
        session.add(
            Event(
                user_id=user.id,
                title="Meeting",
                start_at=start,
                end_at=start + timedelta(hours=1),
            )
        )
        task = TaskService(session, user.id).create("Call team", estimated_minutes=30)
        task_id = task.id
        session.commit()
    moved = client.post(
        f"/tasks/{task_id}/plan-action",
        data={"action": "tomorrow"},
        follow_redirects=False,
    )
    assert moved.status_code == 303
    with Session(get_engine()) as session:
        task = session.get(Task, task_id)
        assert task.scheduled_start.replace(tzinfo=UTC) == start + timedelta(hours=1)
        assert task.scheduled_end - task.scheduled_start == timedelta(minutes=30)
    assert (
        client.post(f"/tasks/{task_id}/unschedule", follow_redirects=False).status_code
        == 303
    )
    with Session(get_engine()) as session:
        assert session.get(Task, task_id).scheduled_start is None


def test_keep_overdue_preserves_deadline_and_records_history(client):
    with Session(get_engine()) as session:
        user = session.scalar(select(User).where(User.username == "local"))
        deadline = datetime.now(UTC) - timedelta(days=1)
        task = TaskService(session, user.id).create("Past task", deadline=deadline)
        task_id = task.id
    response = client.post(
        f"/tasks/{task_id}/plan-action",
        data={"action": "keep_overdue"},
        follow_redirects=False,
    )
    assert response.status_code == 303
    with Session(get_engine()) as session:
        task = session.get(Task, task_id)
        assert task.deadline.replace(tzinfo=UTC) == deadline.replace(tzinfo=UTC)
        assert (
            "task_kept_overdue"
            in session.scalars(
                select(ActivityLog.action).where(ActivityLog.task_id == task_id)
            ).all()
        )


def test_tonight_skips_meeting_and_overdue_task_can_still_be_planned(client):
    with Session(get_engine()) as session:
        user = session.scalar(select(User).where(User.username == "local"))
        now = datetime(2026, 10, 8, 12, tzinfo=UTC)
        day = now.astimezone(ZoneInfo(user.timezone)).date()
        start = local_boundary(day, datetime.min.time().replace(hour=18), user.timezone)
        session.add(
            Event(
                user_id=user.id,
                title="Evening meeting",
                start_at=start,
                end_at=start + timedelta(hours=1),
            )
        )
        task = TaskService(session, user.id).create(
            "Overdue work",
            deadline=now - timedelta(days=1),
            estimated_minutes=45,
        )
        slot = next_slot(session, user, task, "tonight", now)
        assert slot == (
            start + timedelta(hours=1),
            start + timedelta(hours=1, minutes=45),
        )
        proposed = propose_day(session, user, day + timedelta(days=1), now)
        assert any(block.task_id == task.id for block in proposed)


def test_free_slot_edges_and_dst_boundary():
    start = datetime(2026, 10, 8, 9, tzinfo=UTC)
    assert first_free(
        start,
        start + timedelta(hours=2),
        30,
        [(start + timedelta(minutes=15), start + timedelta(hours=1))],
    ) == (start + timedelta(hours=1), start + timedelta(hours=1, minutes=30))
    spring = local_boundary(
        datetime(2026, 3, 8).date(),
        datetime.min.time().replace(hour=2, minute=30),
        "America/New_York",
    )
    assert spring.astimezone(ZoneInfo("America/New_York")).hour == 3


def test_day_agenda_thoughts_and_batch_save_are_atomic(client):
    from app.models import Reminder, ThoughtPage

    with Session(get_engine()) as session:
        user = session.scalar(select(User).where(User.username == "local"))
        day = future_day(user)
        session.add(
            ThoughtPage(user_id=user.id, entry_date=day, body="Prepare the launch")
        )
        task = TaskService(session, user.id).create("Plan this task")
        task_id = task.id
        session.commit()
    assert "Prepare the launch" in client.get(f"/plan?day={day}").text

    def row(kind, title, start="09:00", end="09:30", **extra):
        return dict(
            kind=kind, title=title, start=f"{day}T{start}", end=f"{day}T{end}", **extra
        )

    bad = client.post(
        "/api/plan/apply",
        json={
            "day": str(day),
            "items": [
                row("task", "Must roll back"),
                row("event", "Invalid", end="08:00"),
            ],
        },
    )
    assert bad.status_code == 422
    with Session(get_engine()) as session:
        assert (
            session.scalar(select(Task).where(Task.title == "Must roll back")) is None
        )
    saved = client.post(
        "/api/plan/apply",
        json={
            "day": str(day),
            "items": [
                row("task", "Plan this task", id=task_id),
                row("event", "Launch meeting", "10:00", "11:00"),
                row(
                    "reminder",
                    "Bring slides",
                    "09:45",
                    "09:55",
                    target_kind="task",
                    target_id=task_id,
                    channel="browser",
                ),
                row("reminder", "Standalone alert", "12:00", "12:10"),
            ],
        },
    )
    assert saved.status_code == 200, saved.text
    with Session(get_engine()) as session:
        task = session.get(Task, task_id)
        assert task.scheduled_start.hour == 3  # 09:00 in Asia/Kolkata
        assert task.scheduled_start.minute == 30
        event = session.scalar(select(Event).where(Event.title == "Launch meeting"))
        assert event is not None
        reminder = session.scalar(
            select(Reminder).where(Reminder.title == "Bring slides")
        )
        assert reminder.task_id == task_id
        assert reminder.channel == "browser"
        standalone = session.scalar(
            select(Reminder).where(Reminder.title == "Standalone alert")
        )
        assert standalone.task_id is not None
    agenda = client.get(f"/plan?day={day}").text
    assert "Launch meeting" in agenda and "Bring slides" in agenda
    changed = client.post(
        "/api/plan/apply",
        json={
            "day": str(day),
            "items": [row("task", "Moved task", "14:00", "14:30", id=task_id)],
        },
    )
    assert changed.status_code == 200
    assert (
        client.post(
            "/api/plan/apply",
            json={"day": str(day), "items": [row("task", "Missing", id=999999)]},
        ).status_code
        == 422
    )


def test_project_notes_persist_and_active_tasks_can_be_deleted(client):
    from app.models import Project

    with Session(get_engine()) as session:
        user = session.scalar(select(User).where(User.username == "local"))
        project = Project(user_id=user.id, name="Context project")
        session.add(project)
        session.commit()
        project_id = project.id
        task = TaskService(session, user.id).create(
            "Delete active task", project_id=project_id
        )
        task_id = task.id
    saved = client.post(
        f"/projects/{project_id}/notes", data={"notes": "Decision: use the new plan"}
    )
    assert saved.status_code == 200
    assert "Decision: use the new plan" in saved.text
    assert (
        client.post(f"/tasks/{task_id}/delete", follow_redirects=False).status_code
        == 303
    )
    with Session(get_engine()) as session:
        assert session.get(Task, task_id) is None
        assert session.get(Project, project_id).notes == "Decision: use the new plan"


def test_saving_unchanged_reminder_does_not_rearm_delivery(client):
    from app.models import Reminder, ReminderStatus
    from app.services.reminder_service import ReminderService

    with Session(get_engine()) as session:
        user = session.scalar(select(User).where(User.username == "local"))
        day = future_day(user)
        when = local_boundary(day, datetime.min.time().replace(hour=10), user.timezone)
        task = TaskService(session, user.id).create("Reminder target")
        reminder = ReminderService(session, user.id).create(
            title="Already delivered", task_id=task.id, scheduled_at=when
        )
        reminder.status = ReminderStatus.sent
        session.commit()
        reminder_id = reminder.id
    result = client.post(
        "/api/plan/apply",
        json={
            "day": str(day),
            "items": [
                {
                    "kind": "reminder",
                    "id": reminder_id,
                    "title": "Already delivered",
                    "start": f"{day}T10:00",
                    "end": f"{day}T10:10",
                }
            ],
        },
    )
    assert result.status_code == 200
    with Session(get_engine()) as session:
        assert session.get(Reminder, reminder_id).status == ReminderStatus.sent


def test_thoughtbox_subpoints_save_as_nested_unscheduled_subtasks(client):
    with Session(get_engine()) as session:
        user = session.scalar(select(User).where(User.username == "local"))
        day = future_day(user)
    result = client.post(
        "/api/plan/apply",
        json={
            "day": str(day),
            "items": [
                {
                    "kind": "task",
                    "title": "Main thought",
                    "start": f"{day}T09:00",
                    "end": f"{day}T10:00",
                    "subtasks": [
                        {
                            "title": "First sub-point",
                            "children": [{"title": "Nested step"}],
                        },
                        {"title": "Second sub-point"},
                    ],
                },
                {
                    "kind": "event",
                    "title": "Thought meeting",
                    "start": f"{day}T11:00",
                    "end": f"{day}T12:00",
                    "description": "Meeting context from sub-points",
                },
            ],
        },
    )
    assert result.status_code == 200, result.text
    with Session(get_engine()) as session:
        tasks = {task.title: task for task in session.scalars(select(Task))}
        parent = tasks["Main thought"]
        parent_id = parent.id
        assert tasks["First sub-point"].parent_task_id == parent.id
        assert tasks["Second sub-point"].parent_task_id == parent.id
        assert tasks["Nested step"].parent_task_id == tasks["First sub-point"].id
        assert parent.scheduled_start is not None
        for title in ("First sub-point", "Second sub-point", "Nested step"):
            assert tasks[title].scheduled_start is None
            assert tasks[title].scheduled_end is None
        user = session.scalar(select(User).where(User.username == "local"))
        proposed_ids = {
            proposal.task_id for proposal in propose_day(session, user, day)
        }
        assert not proposed_ids.intersection(task.id for task in tasks.values())
        event = session.scalar(select(Event).where(Event.title == "Thought meeting"))
        assert event.description == "Meeting context from sub-points"
    agenda = client.get(f"/plan?day={day}")
    assert agenda.status_code == 200
    assert "subtasks_preview" in agenda.text and "Nested step" in agenda.text
    # Saving the existing plan again must not duplicate its subtasks.
    result = client.post(
        "/api/plan/apply",
        json={
            "day": str(day),
            "items": [
                {
                    "id": parent_id,
                    "kind": "task",
                    "title": "Main thought",
                    "start": f"{day}T09:00",
                    "end": f"{day}T10:00",
                }
            ],
        },
    )
    assert result.status_code == 200
    with Session(get_engine()) as session:
        assert len(list(session.scalars(select(Task)))) == 4


def test_invalid_subtask_rolls_back_parent_and_siblings(client):
    with Session(get_engine()) as session:
        user = session.scalar(select(User).where(User.username == "local"))
        day = future_day(user)
    response = client.post(
        "/api/plan/apply",
        json={
            "day": str(day),
            "items": [
                {
                    "kind": "task",
                    "title": "Rollback parent",
                    "start": f"{day}T09:00",
                    "end": f"{day}T10:00",
                    "subtasks": [{"title": "Valid child"}, {"title": "   "}],
                }
            ],
        },
    )
    assert response.status_code == 422
    with Session(get_engine()) as session:
        assert list(session.scalars(select(Task))) == []
