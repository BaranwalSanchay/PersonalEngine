from datetime import UTC, datetime, timedelta

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import inspect, select, text
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_engine
from app.main import app
from app.models import (
    ActivityLog,
    Event,
    IntegrationAccount,
    Priority,
    RecurrenceRule,
    Reminder,
    TaskStatus,
    User,
)
from app.repositories import (
    ProjectRepository,
    TagRepository,
    TaskRepository,
    UserRepository,
)
from app.services import TaskService


@pytest.fixture
def database(tmp_path, monkeypatch):
    database_url = f"sqlite:///{(tmp_path / 'test.db').as_posix()}"
    monkeypatch.setenv("DATABASE_URL", database_url)
    get_settings.cache_clear()
    get_engine.cache_clear()
    config = Config("alembic.ini")
    command.upgrade(config, "head")
    try:
        yield get_engine()
    finally:
        get_engine().dispose()
        get_engine.cache_clear()
        get_settings.cache_clear()


def test_migration_and_local_user(database):
    tables = set(inspect(database).get_table_names())
    assert {
        "users",
        "projects",
        "tasks",
        "tags",
        "task_tags",
        "reminders",
        "events",
        "recurrence_rules",
        "activity_logs",
        "integration_accounts",
    } <= tables
    with database.connect() as connection:
        version = connection.execute(text("SELECT version_num FROM alembic_version"))
        assert version.scalar()
    with TestClient(app) as client:
        assert client.get("/health").status_code == 200
        assert client.get("/ready").status_code == 200
    with Session(database) as session:
        user = session.scalar(select(User).where(User.username == "local"))
        assert user is not None
        assert user.timezone == "Asia/Kolkata"
        assert UserRepository(session).local_user().id == user.id


def test_task_crud_ownership_and_history(database):
    with Session(database) as session:
        owner = UserRepository(session).local_user()
        other = User(username="other", display_name="Other")
        session.add(other)
        session.flush()
        project = ProjectRepository(session, owner.id).add("Thesis")
        tag = TagRepository(session, owner.id).add("research")
        other_project = ProjectRepository(session, other.id).add("Private")
        session.commit()

        service = TaskService(session, owner.id)
        start = datetime(2026, 10, 8, 14, tzinfo=UTC)
        deadline = start + timedelta(days=2)
        task = service.create(
            " Finish analysis ",
            priority=Priority.high,
            project_id=project.id,
            tag_ids=[tag.id],
            deadline=deadline,
            scheduled_start=start,
            scheduled_end=start + timedelta(hours=2),
        )
        assert task.title == "Finish analysis"
        assert task.manual_priority == Priority.high
        assert task.created_at is not None
        assert task.updated_at is not None
        assert task.deadline != task.scheduled_end
        assert [item.name for item in task.tags] == ["research"]
        assert TaskRepository(session, owner.id).get(task.id) is not None
        assert TaskRepository(session, other.id).get(task.id) is None
        assert len(TaskRepository(session, owner.id).list()) == 1
        with pytest.raises(ValueError, match="Project does not belong"):
            service.create("Invalid", project_id=other_project.id)
        with pytest.raises(ValueError, match="Scheduled end"):
            service.create("Invalid", scheduled_end=start)
        service.update(task.id, title="Finish report", manual_priority="critical")
        assert task.manual_priority == Priority.critical
        assert service.complete(task.id).status == TaskStatus.completed
        assert task.completed_at is not None
        assert service.reopen(task.id).completed_at is None
        assert service.cancel(task.id).cancelled_at is not None
        assert session.scalar(select(ActivityLog).where(ActivityLog.task_id == task.id))


def test_other_domain_models_persist(database):
    with Session(database) as session:
        user = UserRepository(session).local_user()
        now = datetime(2026, 10, 8, 12, tzinfo=UTC)
        rule = RecurrenceRule(user_id=user.id, rrule="FREQ=WEEKLY;BYDAY=MO")
        event = Event(
            user_id=user.id,
            title="Meeting",
            start_at=now,
            end_at=now + timedelta(hours=1),
        )
        integration = IntegrationAccount(
            user_id=user.id, provider="ics", external_user_id="local"
        )
        session.add_all([rule, event, integration])
        session.flush()
        reminder = Reminder(
            user_id=user.id,
            event_id=event.id,
            title="Meeting soon",
            scheduled_at=now - timedelta(minutes=30),
        )
        session.add(reminder)
        session.commit()
        assert session.get(Reminder, reminder.id).event_id == event.id
        assert session.get(RecurrenceRule, rule.id).rrule == "FREQ=WEEKLY;BYDAY=MO"
        assert session.get(IntegrationAccount, integration.id).provider == "ics"
        session.delete(reminder)
        session.flush()
        session.delete(event)
        session.delete(rule)
        session.delete(integration)
        session.commit()
        assert session.get(Event, event.id) is None
