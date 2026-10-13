from datetime import UTC, datetime, timedelta

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import Base, get_engine
from app.main import app
from app.models import Project, Task, TaskStatus, User
from app.services.analytics_service import dashboard
from app.services.archive_service import import_archive


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv(
        "DATABASE_URL", f"sqlite:///{(tmp_path / 'analytics.db').as_posix()}"
    )
    get_settings.cache_clear()
    get_engine.cache_clear()
    command.upgrade(Config("alembic.ini"), "head")
    with TestClient(app) as test_client:
        yield test_client
    get_engine().dispose()
    get_engine.cache_clear()
    get_settings.cache_clear()


def test_analytics_review_metrics_and_escaping(client):
    now = datetime.now(UTC)
    with Session(get_engine()) as session:
        user = session.scalar(select(User).where(User.username == "local"))
        project = Project(user_id=user.id, name="Research <script>")
        session.add(project)
        session.flush()
        session.add_all(
            [
                Task(
                    user_id=user.id,
                    project_id=project.id,
                    title="Finished <script>",
                    status=TaskStatus.completed,
                    completed_at=now,
                    deadline=now - timedelta(hours=2),
                    estimated_minutes=30,
                    actual_minutes=45,
                ),
                Task(
                    user_id=user.id,
                    project_id=project.id,
                    title="Late work",
                    deadline=now - timedelta(days=1),
                ),
            ]
        )
        session.commit()
        metrics = dashboard(session, user.id, user.timezone, now)
        assert metrics["completed_week"] == 1
        assert metrics["overdue_count"] == 1
        assert metrics["average_lateness_hours"] == 2
        assert metrics["estimate_minutes"] == 30
        assert metrics["actual_minutes"] == 45
        assert metrics["review"]["projects_progress"][0]["name"] == "Research <script>"
    assert client.get("/analytics").status_code == 200
    review = client.get("/review")
    assert review.status_code == 200
    assert "Finished &lt;script&gt;" in review.text
    assert "Finished <script>" not in review.text


def test_archive_round_trip_and_fresh_database_guard(client, tmp_path):
    with Session(get_engine()) as session:
        user = session.scalar(select(User).where(User.username == "local"))
        session.add(Task(user_id=user.id, title="Keep this task"))
        session.commit()
    response = client.get("/data/export")
    assert response.status_code == 200
    archive = response.json()
    assert archive["version"] == 2
    assert len(archive["tables"]["tasks"]) == 1
    assert (
        client.post(
            "/data/import", files={"archive": ("data.json", response.content)}
        ).status_code
        == 422
    )

    engine = create_engine(f"sqlite:///{(tmp_path / 'restored.db').as_posix()}")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        session.add(
            User(
                id=archive["tables"]["users"][0]["id"],
                username="local",
                display_name="Local",
                timezone="Asia/Kolkata",
            )
        )
        session.commit()
        counts = import_archive(session, archive)
        assert counts["tasks"] == 1
        assert session.scalar(select(Task).where(Task.title == "Keep this task"))
        with pytest.raises(ValueError, match="fresh"):
            import_archive(session, archive)
    engine.dispose()


def test_cross_site_write_rejected(client):
    response = client.post(
        "/api/capture",
        json={"text": "Do something"},
        headers={"Origin": "https://attacker.example"},
    )
    assert response.status_code == 403
