from datetime import UTC, datetime

import httpx
import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db import get_engine
from app.integrations.telegram.relay import sync_once
from app.models import CaptureRecord, Task
from app.repositories import UserRepository
from cloud.telegram_relay import RelaySettings, create_app


@pytest.fixture
def relay_settings(tmp_path):
    return RelaySettings(
        database=tmp_path / "cloud.sqlite3",
        webhook_secret="w" * 48,
        sync_secret="s" * 48,
        allowed_chat_ids="123,-456",
    )


def update(update_id=50, user_id=123, chat_id=123, chat_type="private"):
    return {
        "update_id": update_id,
        "message": {
            "text": "/task Offline report tomorrow 8 PM",
            "date": int(datetime(2026, 10, 20, 6, tzinfo=UTC).timestamp()),
            "chat": {"id": chat_id, "type": chat_type},
            "from": {"id": user_id},
        },
    }


def test_cloud_survives_restart_and_authenticates_both_channels(relay_settings):
    webhook_headers = {"X-Telegram-Bot-Api-Secret-Token": "w" * 48}
    sync_headers = {"Authorization": "Bearer " + "s" * 48}
    with TestClient(create_app(relay_settings)) as cloud:
        assert cloud.post("/telegram", json=update()).status_code == 401
        assert cloud.get("/updates").status_code == 401
        assert cloud.post("/ack", json={"update_ids": [50]}).status_code == 401
        reply = cloud.post("/telegram", headers=webhook_headers, json=update())
        assert reply.json()["method"] == "sendMessage"
        cloud.post("/telegram", headers=webhook_headers, json=update())
    # A new process can still retrieve the message after the computer is offline.
    with TestClient(create_app(relay_settings)) as cloud:
        rows = cloud.get("/updates", headers=sync_headers).json()["updates"]
        assert len(rows) == 1
        assert rows[0]["text"] == update()["message"]["text"]
        cloud.post("/ack", headers=sync_headers, json={"update_ids": [50]})
        cloud.post("/telegram", headers=webhook_headers, json=update())
        assert cloud.get("/updates", headers=sync_headers).json() == {"updates": []}


def test_cloud_rejects_unknown_chat_and_groups_without_user_allowlist(relay_settings):
    headers = {"X-Telegram-Bot-Api-Secret-Token": "w" * 48}
    with TestClient(create_app(relay_settings)) as cloud:
        cloud.post("/telegram", headers=headers, json=update(chat_id=999))
        cloud.post(
            "/telegram",
            headers=headers,
            json=update(chat_id=-456, chat_type="group"),
        )
        rows = cloud.get(
            "/updates", headers={"Authorization": "Bearer " + "s" * 48}
        ).json()["updates"]
        assert rows == []


def test_sync_retries_after_ack_failure_without_duplicates(
    relay_settings, tmp_path, monkeypatch
):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path.as_posix()}/local.db")
    get_settings.cache_clear()
    get_engine.cache_clear()
    command.upgrade(Config("alembic.ini"), "head")
    with Session(get_engine()) as session:
        UserRepository(session).local_user("Asia/Kolkata")
        session.commit()
    settings = Settings(
        enable_telegram=True,
        telegram_bot_token="123:fake",
        telegram_allowed_chat_ids="123",
        telegram_allowed_user_ids="",
        telegram_relay_url="https://relay.test",
        telegram_relay_sync_secret="s" * 48,
    )
    try:
        with TestClient(create_app(relay_settings)) as cloud:
            invalid = update(update_id=49)
            invalid["message"]["text"] = "/task Bad date 2026-99-99 8 PM"
            cloud.post(
                "/telegram",
                headers={"X-Telegram-Bot-Api-Secret-Token": "w" * 48},
                json=invalid,
            )
            cloud.post(
                "/telegram",
                headers={"X-Telegram-Bot-Api-Secret-Token": "w" * 48},
                json=update(),
            )
            fail_ack = True

            def transport(request):
                if request.url.path == "/ack" and fail_ack:
                    return httpx.Response(503)
                response = cloud.request(
                    request.method,
                    request.url.path,
                    headers=request.headers,
                    content=request.content,
                )
                return httpx.Response(response.status_code, content=response.content)

            with httpx.Client(transport=httpx.MockTransport(transport)) as client:
                with pytest.raises(httpx.HTTPStatusError):
                    sync_once(settings, client)
                fail_ack = False
                assert sync_once(settings, client) == 1
                assert sync_once(settings, client) == 0
            pending = cloud.get(
                "/updates", headers={"Authorization": "Bearer " + "s" * 48}
            ).json()["updates"]
            assert [row["update_id"] for row in pending] == [49]
        with Session(get_engine()) as session:
            assert session.scalar(select(func.count()).select_from(Task)) == 1
            assert session.scalar(select(func.count()).select_from(CaptureRecord)) == 1
            task = session.scalar(select(Task))
            # "Tomorrow" is relative to October 20, not the day sync runs.
            assert task.deadline.replace(tzinfo=UTC) == datetime(
                2026, 10, 21, 14, 30, tzinfo=UTC
            )
    finally:
        get_engine().dispose()
        get_engine.cache_clear()
        get_settings.cache_clear()
