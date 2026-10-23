from datetime import datetime
from zoneinfo import ZoneInfo

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_engine
from app.main import app
from app.models import Task, ThoughtPage, User


def test_thoughtbox_pages_are_dated_and_saved(tmp_path, monkeypatch):
    monkeypatch.setenv(
        "DATABASE_URL", f"sqlite:///{(tmp_path / 'thoughtbox.db').as_posix()}"
    )
    monkeypatch.setenv("ENABLE_REMINDER_SCHEDULER", "false")
    monkeypatch.setenv("ENABLE_RECURRENCE_SCHEDULER", "false")
    get_settings.cache_clear()
    get_engine.cache_clear()
    command.upgrade(Config("alembic.ini"), "head")
    try:
        with TestClient(app) as client:
            today = datetime.now(ZoneInfo("Asia/Kolkata")).date().isoformat()
            assert today in client.get("/thoughtbox").text
            older = "2025-01-02"
            saved = client.post(
                f"/thoughtbox/{older}",
                data={"body": "• First\n    ◦ Second"},
                follow_redirects=False,
            )
            assert saved.status_code == 303
            assert "Second" in client.get(f"/thoughtbox/{older}").text
            assert older in client.get("/thoughtbox").text
            with Session(get_engine()) as session:
                user = session.scalar(select(User).where(User.username == "local"))
                pages = session.scalars(
                    select(ThoughtPage).where(ThoughtPage.user_id == user.id)
                ).all()
                assert len(pages) == 1
                assert pages[0].body == "• First\n    ◦ Second"
            created = client.post(
                "/tasks", data={"title": "Finish note"}, follow_redirects=False
            )
            task_id = int(created.headers["location"].rsplit("/", 1)[1])
            client.post(f"/api/tasks/{task_id}/completion", json={"completed": True})
            assert f'data-task-completion="{task_id}"' in client.get("/tasks").text
            deleted = client.post(
                f"/tasks/{task_id}/delete-completed", follow_redirects=False
            )
            assert deleted.status_code == 303
            with Session(get_engine()) as session:
                assert session.get(Task, task_id) is None
    finally:
        get_engine().dispose()
        get_engine.cache_clear()
        get_settings.cache_clear()
