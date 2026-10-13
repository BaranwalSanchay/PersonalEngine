from datetime import UTC, datetime, timedelta

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_engine
from app.main import app
from app.models import Project, RecurrenceRule, Reminder, Tag, Task, User
from app.services import TaskService
from app.services.project_service import ProjectService
from app.services.search_service import (
    PostgreSQLFTSAdapter,
    SearchFilters,
    SearchService,
    parse_query,
)


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv(
        "DATABASE_URL", f"sqlite:///{(tmp_path / 'search.db').as_posix()}"
    )
    get_settings.cache_clear()
    get_engine.cache_clear()
    command.upgrade(Config("alembic.ini"), "head")
    with TestClient(app) as test_client:
        yield test_client
    get_engine().dispose()
    get_engine.cache_clear()
    get_settings.cache_clear()


def test_fts_and_structured_filters(client):
    now = datetime(2026, 10, 8, 6, 30, tzinfo=UTC)
    with Session(get_engine()) as session:
        user = session.scalar(select(User).where(User.username == "local"))
        other = User(username="other", display_name="Other")
        session.add(other)
        session.flush()
        project = ProjectService(session, user.id).create(name="Thesis")
        service = TaskService(session, user.id)
        task = service.create(
            "Compare datasets",
            description="Review benchmark results",
            priority="high",
            project_id=project.id,
            tag_names=["research"],
            context="laptop",
            deadline=now + timedelta(days=3),
            scheduled_start=now + timedelta(days=1),
            estimated_minutes=45,
        )
        service.create("Buy groceries", priority="low")
        session.add(Task(user_id=other.id, title="Secret benchmark", status="planned"))
        session.commit()
        search = SearchService(session, user.id, user.timezone)
        for term in ("Compare", "benchmark", "research", "Thesis", "laptop"):
            assert [item.id for item in search.tasks(SearchFilters(text=term))] == [
                task.id
            ]
        assert search.tasks(SearchFilters(text="Secret")) == []
        parsed = parse_query(
            'project:"Thesis" tag:research priority:high status:open '
            "due:<7d context:laptop benchmark"
        )
        assert [item.id for item in search.tasks(parsed, now)] == [task.id]
        assert [
            item.id for item in search.tasks(SearchFilters(due="2026-10-11"), now)
        ] == [task.id]
        assert [
            item.id for item in search.tasks(SearchFilters(scheduled="2026-10-09"), now)
        ] == [task.id]
        assert [
            item.id
            for item in search.tasks(SearchFilters(source="web", priority="low"), now)
        ] != [task.id]
        assert [item.id for item in search.tasks(SearchFilters(recurring="no"), now)]
        assert search.tasks(SearchFilters(reminder="yes"), now) == []
        assert [item.id for item in search.tasks(SearchFilters(sort="deadline"), now)][
            0
        ] == task.id
        assert [item.id for item in search.tasks(SearchFilters(sort="priority"), now)][
            0
        ] == task.id
        due_today = service.create("Submit notes", deadline=now + timedelta(hours=4))
        assert [item.id for item in search.tasks(SearchFilters(due="today"), now)] == [
            due_today.id
        ]
        rule = RecurrenceRule(user_id=user.id, rrule="FREQ=WEEKLY")
        session.add(rule)
        session.flush()
        task.recurrence_rule_id = rule.id
        session.add(
            Reminder(
                user_id=user.id,
                task_id=task.id,
                title="Review results",
                scheduled_at=now + timedelta(days=2),
            )
        )
        session.commit()
        assert [
            item.id for item in search.tasks(SearchFilters(recurring="yes"), now)
        ] == [task.id]
        assert [
            item.id for item in search.tasks(SearchFilters(reminder="yes"), now)
        ] == [task.id]
        service.update(task.id, title="Compare models", tag_names=["analysis"])
        assert search.tasks(SearchFilters(text="datasets")) == []
        assert [item.id for item in search.tasks(SearchFilters(text="analysis"))] == [
            task.id
        ]
        ProjectService(session, user.id).update(project.id, name="Dissertation")
        assert [
            item.id for item in search.tasks(SearchFilters(text="Dissertation"))
        ] == [task.id]
        tag = session.scalar(select(Tag).where(Tag.name == "analysis"))
        tag.name = "experiments"
        session.commit()
        assert [
            item.id for item in search.tasks(SearchFilters(text="experiments"))
        ] == [task.id]
        assert search.tasks(SearchFilters(text="analysis")) == []

    predicate = PostgreSQLFTSAdapter.predicate("benchmark")
    compiled = str(predicate.compile(dialect=postgresql.dialect()))
    assert "to_tsvector" in compiled and "websearch_to_tsquery" in compiled


def test_search_grid_and_bulk_edit(client):
    first = client.post("/tasks", data={"title": "First task"}, follow_redirects=False)
    second = client.post(
        "/tasks", data={"title": "Second task"}, follow_redirects=False
    )
    first_id = int(first.headers["location"].rsplit("/", 1)[1])
    second_id = int(second.headers["location"].rsplit("/", 1)[1])
    grid = client.get("/tasks/grid")
    assert grid.status_code == 200
    assert "First task" in grid.text and "Second task" in grid.text
    assert client.get("/search?q=First").status_code == 200
    assert "Second task" not in client.get("/search?q=First").text
    assert client.get("/search?q=due:bad").status_code == 422
    assert client.get("/tasks/grid?status=unknown").status_code == 422
    assert client.get("/tasks/grid?sort=unknown").status_code == 422
    assert client.get("/tasks/grid?columns=title&columns=context").status_code == 200

    inline = client.post(
        f"/tasks/{first_id}/inline",
        data={
            "title": "Renamed task",
            "status": "planned",
            "priority": "critical",
            "context": "phone",
            "deadline": "2026-10-12T12:00",
        },
        follow_redirects=False,
    )
    assert inline.status_code == 303
    assert "Renamed task" in client.get(f"/tasks/{first_id}").text
    bad = client.post(f"/tasks/{first_id}/inline", data={"priority": "invalid"})
    assert bad.status_code == 422
    missing = client.post("/tasks/9999/inline", data={"title": "No"})
    assert missing.status_code == 404

    ids = [str(first_id), str(second_id)]
    status = client.post(
        "/tasks/bulk",
        data={"task_ids": ids, "action": "status", "status_value": "completed"},
        follow_redirects=False,
    )
    assert status.status_code == 303
    tags = client.post(
        "/tasks/bulk",
        data={"task_ids": ids, "action": "tags", "tag_value": "review"},
        follow_redirects=False,
    )
    assert tags.status_code == 303
    project = client.post(
        "/projects", data={"name": "Work", "status": "active"}, follow_redirects=False
    )
    project_id = int(project.headers["location"].rsplit("/", 1)[1])
    assigned = client.post(
        "/tasks/bulk",
        data={"task_ids": ids, "action": "project", "project_value": str(project_id)},
        follow_redirects=False,
    )
    assert assigned.status_code == 303
    with Session(get_engine()) as session:
        for task_id in (first_id, second_id):
            task = session.get(Task, task_id)
            assert task.status.value == "completed"
            assert task.completed_at is not None
            assert task.project_id == project_id
            assert "review" in [tag.name for tag in task.tags]
        assert session.scalar(select(Project).where(Project.id == project_id))
        other = User(username="other", display_name="Other")
        session.add(other)
        session.flush()
        foreign = Task(user_id=other.id, title="Private", status="planned")
        session.add(foreign)
        session.commit()
        foreign_id = foreign.id
    mixed = client.post(
        "/tasks/bulk",
        data={
            "task_ids": [str(first_id), str(foreign_id)],
            "action": "status",
            "status_value": "cancelled",
        },
    )
    assert mixed.status_code == 404
    with Session(get_engine()) as session:
        assert session.get(Task, first_id).status.value == "completed"
    assert client.post("/tasks/bulk", data={"action": "status"}).status_code == 422
    assert (
        client.post(
            "/tasks/bulk",
            data={
                "task_ids": ["9999"],
                "action": "status",
                "status_value": "completed",
            },
        ).status_code
        == 404
    )


def test_fts_backfill_on_upgrade(tmp_path, monkeypatch):
    monkeypatch.setenv(
        "DATABASE_URL", f"sqlite:///{(tmp_path / 'backfill.db').as_posix()}"
    )
    get_settings.cache_clear()
    get_engine.cache_clear()
    config = Config("alembic.ini")
    command.upgrade(config, "22fc5f7b0e78")
    with Session(get_engine()) as session:
        user = User(username="local", display_name="Local User")
        session.add(user)
        session.flush()
        session.execute(
            text(
                "INSERT INTO tasks (user_id, title, description, status, "
                "manual_priority, source, created_at, updated_at) "
                "VALUES (:user_id, :title, '', 'planned', 'medium', 'web', :now, :now)"
            ),
            {
                "user_id": user.id,
                "title": "Existing archive",
                "now": datetime.now(UTC).isoformat(),
            },
        )
        session.commit()
    command.upgrade(config, "head")
    with get_engine().connect() as connection:
        assert connection.execute(
            text("SELECT rowid FROM task_search WHERE task_search MATCH 'archive'")
        ).scalar()
    get_engine().dispose()
    get_engine.cache_clear()
    get_settings.cache_clear()
