import asyncio
from types import SimpleNamespace

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db import get_engine
from app.integrations.telegram import bot
from app.integrations.telegram.bot import (
    apply_action,
    authorized,
    build_application,
    capture_message,
    command_text,
    ids,
    on_callback,
    on_message,
)
from app.models import CaptureRecord, Reminder, Task, TaskStatus
from app.repositories import UserRepository


@pytest.fixture
def database(tmp_path, monkeypatch):
    monkeypatch.setenv(
        "DATABASE_URL", f"sqlite:///{(tmp_path / 'telegram.db').as_posix()}"
    )
    get_settings.cache_clear()
    get_engine.cache_clear()
    command.upgrade(Config("alembic.ini"), "head")
    with Session(get_engine()) as session:
        UserRepository(session).local_user("Asia/Kolkata")
        session.commit()
    yield
    get_engine().dispose()
    get_engine.cache_clear()
    get_settings.cache_clear()


def test_allowlist_rejects_unknown_sender_and_group_without_user_ids():
    settings = Settings(
        telegram_allowed_chat_ids="123,-456", telegram_allowed_user_ids="123"
    )
    private = SimpleNamespace(
        effective_chat=SimpleNamespace(id=123, type="private"),
        effective_user=SimpleNamespace(id=123),
    )
    assert authorized(private, settings)
    assert not authorized(
        SimpleNamespace(
            effective_chat=private.effective_chat,
            effective_user=SimpleNamespace(id=999),
        ),
        settings,
    )
    group = SimpleNamespace(
        effective_chat=SimpleNamespace(id=-456, type="group"),
        effective_user=SimpleNamespace(id=123),
    )
    assert authorized(group, settings)
    assert not authorized(group, Settings(telegram_allowed_chat_ids="-456"))
    assert not authorized(private, Settings())
    with pytest.raises(ValueError):
        ids("123,not-a-number")


@pytest.mark.parametrize(
    ("incoming", "expected"),
    [
        ("/task Finish report", "task: Finish report"),
        (
            "/remind@LocalBot Call professor tomorrow",
            "reminder: Call professor tomorrow",
        ),
        ("/event Meeting tomorrow", "event: Meeting tomorrow"),
        ("Read article", "Read article"),
    ],
)
def test_command_routing(incoming, expected):
    assert command_text(incoming) == expected


def test_capture_and_buttons_use_local_services(database):
    settings = Settings(telegram_app_base_url="https://example.test")
    with Session(get_engine()) as session:
        reply, buttons = capture_message(
            session, "/task Finish report tomorrow 8 PM", settings
        )
        assert "Added task: Finish report" in reply
        assert "Priority: Medium" in reply
        assert buttons.inline_keyboard[-1][0].url.endswith("/tasks/1")
        record = session.scalar(select(CaptureRecord))
        assert record.source == "telegram"
        assert record.raw_text == "/task Finish report tomorrow 8 PM"
        assert session.get(Task, record.item_id).source == "telegram"
        assert (
            apply_action(session, "snooze", record.undo_token)
            == "Snoozed for one hour."
        )
        assert session.scalar(
            select(Reminder).where(Reminder.task_id == record.item_id)
        )
        assert (
            apply_action(session, "tomorrow", record.undo_token)
            == "Scheduled for tomorrow at 9 AM."
        )
        assert session.get(Task, record.item_id).scheduled_start is not None
        assert apply_action(session, "done", record.undo_token) == "Marked done."
        assert session.get(Task, record.item_id).status == TaskStatus.completed
        assert apply_action(session, "undo", record.undo_token) == "Capture undone."
        assert session.get(Task, record.item_id).status == TaskStatus.cancelled


def test_ambiguous_message_falls_back_to_inbox(database):
    with Session(get_engine()) as session:
        reply, _ = capture_message(session, "/task Call professor tomorrow", Settings())
        assert "Saved original text to Inbox" in reply
        task = session.scalar(select(Task))
        assert task.title == "/task Call professor tomorrow"
        assert task.deadline is None


def test_reminder_command_and_snooze(database):
    with Session(get_engine()) as session:
        reply, _ = capture_message(
            session, "/remind Call professor tomorrow 8 PM", Settings()
        )
        assert "Added reminder: Call professor" in reply
        record = session.scalar(select(CaptureRecord))
        assert record.kind == "reminder"
        assert (
            apply_action(session, "snooze", record.undo_token)
            == "Snoozed for one hour."
        )
        assert session.get(Reminder, record.item_id).snoozed_until is not None


def test_disabled_bot_cannot_start():
    with pytest.raises(ValueError, match="Enable Telegram"):
        build_application(Settings())
    with pytest.raises(ValueError, match="ALLOWED_CHAT_IDS"):
        build_application(Settings(enable_telegram=True, telegram_bot_token="123:abc"))


def test_telegram_reply_outage_does_not_lose_capture(database, monkeypatch):
    monkeypatch.setenv("TELEGRAM_ALLOWED_CHAT_IDS", "123")
    get_settings.cache_clear()

    async def unavailable(_text, **_kwargs):
        raise RuntimeError("Telegram unavailable")

    update = SimpleNamespace(
        effective_chat=SimpleNamespace(id=123, type="private"),
        effective_user=SimpleNamespace(id=123),
        effective_message=SimpleNamespace(
            text="/task Keep local capture", reply_text=unavailable
        ),
    )
    with pytest.raises(RuntimeError, match="Telegram unavailable"):
        asyncio.run(on_message(update, None))
    with Session(get_engine()) as session:
        assert session.scalar(select(Task).where(Task.title == "Keep local capture"))


def test_polling_and_webhook_configuration(monkeypatch):
    calls = []
    fake = SimpleNamespace(
        run_polling=lambda **kwargs: calls.append(("polling", kwargs)),
        run_webhook=lambda **kwargs: calls.append(("webhook", kwargs)),
    )
    monkeypatch.setattr(bot, "build_application", lambda _settings: fake)
    monkeypatch.setattr(bot, "ensure_local_user", lambda _settings: None)
    monkeypatch.setattr(bot, "get_settings", lambda: Settings(telegram_mode="polling"))
    bot.main()
    assert calls[0][0] == "polling"
    settings = Settings(
        telegram_mode="webhook",
        telegram_webhook_url="https://example.test/telegram",
        telegram_webhook_secret="a_valid_secret",
    )
    monkeypatch.setattr(bot, "get_settings", lambda: settings)
    bot.main()
    assert calls[1][1]["secret_token"] == "a_valid_secret"
    settings.telegram_webhook_url = "http://example.test/telegram"
    with pytest.raises(ValueError, match="HTTPS"):
        bot.main()


def test_mocked_update_enforces_allowlist_and_responds(database, monkeypatch):
    monkeypatch.setenv("TELEGRAM_ALLOWED_CHAT_IDS", "123")
    monkeypatch.setenv("TELEGRAM_ALLOWED_USER_IDS", "123")
    get_settings.cache_clear()
    replies = []

    async def reply(text, **kwargs):
        replies.append((text, kwargs))

    message = SimpleNamespace(
        text="/task Write summary tomorrow 8 PM", reply_text=reply
    )
    update = SimpleNamespace(
        effective_chat=SimpleNamespace(id=123, type="private"),
        effective_user=SimpleNamespace(id=999),
        effective_message=message,
    )
    asyncio.run(on_message(update, None))
    assert not replies
    with Session(get_engine()) as session:
        assert session.scalar(select(Task)) is None
    update.effective_user.id = 123
    asyncio.run(on_message(update, None))
    assert "Added task: Write summary" in replies[0][0]
    with Session(get_engine()) as session:
        token = session.scalar(select(CaptureRecord)).undo_token

    answers = []

    async def answer(text, **kwargs):
        answers.append(text)

    async def edit_message_reply_markup(**_kwargs):
        return None

    update.callback_query = SimpleNamespace(
        data=f"undo:{token}",
        answer=answer,
        edit_message_reply_markup=edit_message_reply_markup,
    )
    asyncio.run(on_callback(update, None))
    assert answers == ["Capture undone."]
    with Session(get_engine()) as session:
        assert session.scalar(select(Task)).status == TaskStatus.cancelled
