import asyncio
from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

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
from app.integrations.telegram.commands import help_text, parse_when
from app.integrations.telegram.notifications import deliver_reminder, notification_chat
from app.integrations.telegram.views import (
    complete_task,
    daily_view,
    diary_view,
    diaryshow_picker,
    done_picker,
    save_thought,
    select_thought_date,
    think_picker,
)
from app.models import (
    CaptureRecord,
    Event,
    Priority,
    Project,
    RecurrenceRule,
    Reminder,
    ReminderStatus,
    Task,
    TaskList,
    TaskStatus,
    ThoughtPage,
    User,
)
from app.repositories import UserRepository
from app.services.reminder_service import ReminderService, process_due


@pytest.fixture
def alert_transport(monkeypatch):
    from app.integrations.telegram import notifications

    calls = []

    def post(url, **kwargs):
        calls.append((url, kwargs))
        return SimpleNamespace(ok=True, json=lambda: {"ok": True})

    monkeypatch.setattr(notifications.requests, "post", post)
    return calls


def test_alert_existing_reminder_once_and_snooze(database, alert_transport):
    settings = Settings(
        enable_telegram=True,
        telegram_bot_token="123:test",
        telegram_allowed_chat_ids="123",
        telegram_reminder_alerts=True,
    )
    now = datetime.now(UTC)
    with Session(get_engine()) as session:
        user = session.scalar(select(User))
        task = bot.TaskService(session, user.id).create("Report", deadline=now)
        service = ReminderService(session, user.id)
        reminder = service.create(
            title="Submit <report>",
            task_id=task.id,
            scheduled_at=now - timedelta(minutes=1),
            channel="browser",
        )

        def notifier(item):
            deliver_reminder(session, item, settings)

        assert process_due(session, now=now, notifier=notifier) == 1
        assert len(alert_transport) == 1
        assert alert_transport[0][1]["json"]["chat_id"] == 123
        text = alert_transport[0][1]["json"]["text"]
        assert "Submit <report>" in text and "Due:" in text and "IST" in text
        with Session(get_engine()) as competing:
            assert process_due(competing, now=now, notifier=notifier) == 0
        later = now + timedelta(hours=1)
        service.snooze(reminder.id, later)
        assert process_due(session, now=now, notifier=notifier) == 0
        assert process_due(session, now=later, notifier=notifier) == 1
        assert len(alert_transport) == 2


def test_relative_event_alert_follows_edit_and_deleted_event(
    database,
    alert_transport,
):
    settings = Settings(
        enable_telegram=True,
        telegram_bot_token="123:test",
        telegram_allowed_chat_ids="123",
        telegram_reminder_alerts=True,
    )
    with Session(get_engine()) as session:
        capture_message(
            session,
            "/event Meeting | start=2030-05-02 15:00 | remind=30m | channel=telegram",
            settings,
        )
        event = session.scalar(select(Event))
        reminder = session.scalar(select(Reminder))
        assert reminder.relative_to == "start_at"
        assert reminder.offset_minutes == 30
        old_time = reminder.scheduled_at.replace(tzinfo=UTC)
        event.start_at += timedelta(hours=2)
        event.end_at += timedelta(hours=2)
        session.commit()

        def notifier(item):
            deliver_reminder(session, item, settings)

        assert process_due(session, now=old_time, notifier=notifier) == 0
        assert (
            process_due(
                session,
                now=old_time + timedelta(hours=2),
                notifier=notifier,
            )
            == 1
        )
        assert "Starts:" in alert_transport[0][1]["json"]["text"]
        reminder = ReminderService(session, event.user_id).create(
            title="Cancelled meeting",
            event_id=event.id,
            scheduled_at=old_time,
        )
        event.sync_status = "deleted"
        session.commit()
        assert process_due(session, now=old_time, notifier=notifier) == 0
        assert reminder.status == ReminderStatus.cancelled
        assert len(alert_transport) == 1


def test_task_alert_is_explicit_and_completed_tasks_do_not_send(
    database,
    alert_transport,
):
    with Session(get_engine()) as session:
        capture_message(
            session,
            "/task No alert | due=2030-05-02 17:00",
            Settings(),
        )
        assert session.scalar(select(Reminder)) is None
        capture_message(
            session,
            "/task Report | due=2030-05-02 17:00 | remind=2h",
            Settings(),
        )
        reminder = session.scalar(select(Reminder))
        assert reminder.relative_to == "deadline" and reminder.offset_minutes == 120
        bot.TaskService(session, reminder.user_id).complete(reminder.task_id)
        settings = Settings(enable_telegram=True)
        assert (
            process_due(
                session,
                now=datetime(2030, 5, 3, tzinfo=UTC),
                notifier=lambda item: deliver_reminder(session, item, settings),
            )
            == 0
        )
        assert alert_transport == []


def test_alert_failure_redacts_token_and_retries(database, monkeypatch):
    from app.integrations.telegram import notifications

    settings = Settings(
        enable_telegram=True,
        telegram_bot_token="123:SECRET",
        telegram_allowed_chat_ids="123",
        telegram_reminder_alerts=True,
    )
    calls = []

    def post(url, **kwargs):
        calls.append(url)
        if len(calls) == 1:
            raise notifications.requests.ConnectionError(url)
        return SimpleNamespace(ok=True, json=lambda: {"ok": True})

    monkeypatch.setattr(notifications.requests, "post", post)
    now = datetime.now(UTC)
    with Session(get_engine()) as session:
        user = session.scalar(select(User))
        task = bot.TaskService(session, user.id).create("Test")
        reminder = ReminderService(session, user.id).create(
            title="Retry",
            task_id=task.id,
            scheduled_at=now,
        )

        def notifier(item):
            deliver_reminder(session, item, settings)

        process_due(session, now=now, notifier=notifier)
        assert reminder.status == ReminderStatus.pending
        assert "SECRET" not in reminder.last_error
        assert process_due(session, now=now, notifier=notifier) == 0
        process_due(session, now=now + timedelta(minutes=1), notifier=notifier)
        assert reminder.status == ReminderStatus.sent
        assert len(calls) == 2


def test_notification_destination_is_not_broadcast():
    assert (
        Settings(telegram_notification_chat_id="").telegram_notification_chat_id is None
    )
    assert notification_chat(Settings(telegram_allowed_chat_ids="123")) == 123
    with pytest.raises(ValueError, match="NOTIFICATION_CHAT_ID"):
        notification_chat(Settings(telegram_allowed_chat_ids="123,456"))
    with pytest.raises(ValueError, match="NOTIFICATION_CHAT_ID"):
        notification_chat(
            Settings(
                telegram_allowed_chat_ids="123",
                telegram_notification_chat_id=999,
            )
        )


def test_background_job_sends_existing_reminders(
    database, alert_transport, monkeypatch
):
    from app.jobs import reminder_job

    settings = Settings(
        enable_telegram=True,
        telegram_bot_token="123:test",
        telegram_allowed_chat_ids="123",
        telegram_reminder_alerts=True,
    )
    monkeypatch.setattr(reminder_job, "get_settings", lambda: settings)
    with Session(get_engine()) as session:
        user = session.scalar(select(User))
        task = bot.TaskService(session, user.id).create("Existing task")
        ReminderService(session, user.id).create(
            title="Existing reminder",
            task_id=task.id,
            scheduled_at=datetime.now(UTC) - timedelta(minutes=1),
        )
    assert reminder_job.poll_due_reminders() == 1
    assert reminder_job.poll_due_reminders() == 0
    assert len(alert_transport) == 1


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
        build_application(
            Settings(
                enable_telegram=True,
                telegram_bot_token="123:abc",
                telegram_allowed_chat_ids="",
            )
        )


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
    from app.integrations.telegram import notifications

    scheduler_calls = []
    monkeypatch.setattr(
        notifications,
        "start_alert_scheduler",
        lambda _settings: SimpleNamespace(
            shutdown=lambda **kwargs: scheduler_calls.append(kwargs)
        ),
    )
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
    assert calls[0][1]["drop_pending_updates"] is False
    assert calls[0][1]["bootstrap_retries"] == -1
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
    assert scheduler_calls == [{"wait": True}] * 3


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


def test_delayed_message_keeps_sent_date_and_replays_without_duplicate(
    database, monkeypatch
):
    monkeypatch.setenv("TELEGRAM_ALLOWED_CHAT_IDS", "123")
    monkeypatch.setenv("TELEGRAM_ALLOWED_USER_IDS", "")
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123:fake")
    get_settings.cache_clear()
    replies = []

    async def unavailable(text, **kwargs):
        raise RuntimeError("Connection lost after saving")

    async def reply(text, **kwargs):
        replies.append(text)

    message = SimpleNamespace(
        text="/task Catch up tomorrow 8 PM",
        date=datetime(2026, 10, 20, 6, tzinfo=UTC),
        reply_text=unavailable,
    )
    update = SimpleNamespace(
        update_id=12345,
        effective_chat=SimpleNamespace(id=123, type="private"),
        effective_user=SimpleNamespace(id=123),
        effective_message=message,
    )
    with pytest.raises(RuntimeError, match="Connection lost"):
        asyncio.run(on_message(update, None))
    message.reply_text = reply
    asyncio.run(on_message(update, None))
    with Session(get_engine()) as session:
        tasks = session.scalars(select(Task)).all()
        assert len(tasks) == 1
        assert tasks[0].deadline.replace(tzinfo=UTC) == datetime(
            2026, 10, 21, 14, 30, tzinfo=UTC
        )
        assert len(session.scalars(select(CaptureRecord)).all()) == 1
    assert "Added task: Catch up" in replies[0]


def test_structured_task_attributes_and_retry(database):
    with Session(get_engine()) as session:
        user = session.scalar(select(User))
        session.add_all(
            [
                Project(user_id=user.id, name="Work Project"),
                TaskList(user_id=user.id, name="Office tasks"),
            ]
        )
        session.commit()
        text = (
            "/task Write tomorrow's report | due=tomorrow 8 PM | priority=high "
            "| start=tomorrow 6 PM | end=tomorrow 7 PM | duration=45 "
            "| project=Work Project | list=Office tasks | tags=Work,writing "
            "| description=Include figures | context=office | status=planned "
            "| repeat=daily | remind=tomorrow 7 PM | channel=browser"
        )
        request_id = uuid4()
        sent_at = datetime(2030, 5, 1, 6, tzinfo=UTC)
        for _ in range(2):
            reply, _ = capture_message(
                session, text, Settings(), request_id=request_id, captured_at=sent_at
            )
        tasks = session.scalars(select(Task)).all()
        # Recurrence creates the initial task and one upcoming occurrence.
        assert len(tasks) == 2
        record = session.scalar(select(CaptureRecord))
        task = session.get(Task, record.item_id)
        assert task.title == "Write tomorrow's report"
        assert task.manual_priority == Priority.high
        assert task.status == TaskStatus.planned
        assert task.task_list.name == "Office tasks"
        assert task.project.name == "Work Project"
        assert task.description == "Include figures"
        assert task.context == "office"
        assert task.estimated_minutes == 45
        assert sorted(tag.name for tag in task.tags) == ["work", "writing"]
        assert task.deadline.replace(tzinfo=UTC) == datetime(
            2030, 5, 2, 14, 30, tzinfo=UTC
        )
        assert session.scalar(select(RecurrenceRule)).rrule == "FREQ=DAILY"
        assert session.scalar(select(Reminder)).channel == "browser"
        assert len(session.scalars(select(CaptureRecord)).all()) == 1
        assert "Priority: High" in reply


def test_structured_event_and_reminder(database):
    sent_at = datetime(2030, 5, 1, 6, tzinfo=UTC)
    with Session(get_engine()) as session:
        reply, buttons = capture_message(
            session,
            "/event Meeting | start=2030-05-02 15:00 | duration=90 "
            "| location=Office | description=Planning | remind=tomorrow 2 PM",
            Settings(),
            captured_at=sent_at,
        )
        event = session.scalar(select(Event))
        assert event.location == "Office"
        assert event.description == "Planning"
        assert (event.end_at - event.start_at).total_seconds() == 5400
        assert "Location: Office" in reply
        assert [button.text for row in buttons.inline_keyboard for button in row] == [
            "Undo"
        ]
        capture_message(
            session,
            "/remind Call home | at=tomorrow 8 PM | tags=family "
            "| priority=high | description=Ask about travel",
            Settings(),
            captured_at=sent_at,
        )
        reminder = session.scalar(select(Reminder).where(Reminder.task_id.is_not(None)))
        task = session.get(Task, reminder.task_id)
        assert task.description == "Ask about travel"
        assert task.manual_priority == Priority.high
        assert [tag.name for tag in task.tags] == ["family"]


@pytest.mark.parametrize(
    "text",
    [
        "/task Test | priorty=high",
        "/task Test | priority=urgent",
        "/task Test | due=tomorrow",
        "/task Test | duration=0",
        "/task Test | repeat=daily",
        "/task Test | tags=work | tags=other",
        "/task Test | project=Missing",
        "/task Test | list=Missing",
        "/task Test | due=not a date",
        "/task Test | channel=browser",
        "/event Test | start=2030-05-02 15:00 | end=2030-05-02 14:00",
        "/event Test | start=tomorrow 3 PM | priority=high",
        "/remind Test | description=No time",
    ],
)
def test_invalid_attributes_do_not_save_partial_items(database, text):
    with Session(get_engine()) as session:
        with pytest.raises(ValueError):
            capture_message(session, text, Settings())
        for model in (Task, Event, Reminder, CaptureRecord):
            assert session.scalar(select(model)) is None


def test_help_commands_require_authorization_and_do_not_create_tasks(
    database, monkeypatch
):
    monkeypatch.setenv("TELEGRAM_ALLOWED_CHAT_IDS", "123")
    monkeypatch.setenv("TELEGRAM_ALLOWED_USER_IDS", "123")
    get_settings.cache_clear()
    replies = []

    async def reply(text, **kwargs):
        replies.append(text)

    update = SimpleNamespace(
        effective_chat=SimpleNamespace(id=123, type="private"),
        effective_user=SimpleNamespace(id=999),
        effective_message=SimpleNamespace(text="/help task", reply_text=reply),
    )
    asyncio.run(on_message(update, None))
    assert replies == []
    update.effective_user.id = 123
    asyncio.run(on_message(update, None))
    assert "priority:" in replies[-1]
    update.effective_message.text = "/task"
    asyncio.run(on_message(update, None))
    assert "priority:" in replies[-1]
    with Session(get_engine()) as session:
        assert session.scalar(select(Task)) is None


def test_utility_commands_list_and_complete_only_local_tasks(database):
    with Session(get_engine()) as session:
        user = session.scalar(select(User))
        task = Task(user_id=user.id, title="Local task")
        outsider = User(username="other", display_name="Other")
        session.add_all([task, outsider])
        session.flush()
        other_task = Task(user_id=outsider.id, title="Private task")
        session.add(other_task)
        session.commit()
        reply = bot.utility_command(session, "tasks", "")
        assert "Local task" in reply
        assert "Private task" not in reply
        with pytest.raises(LookupError):
            bot.utility_command(session, "done", str(other_task.id))
        bot.utility_command(session, "done", str(task.id))
        assert task.status == TaskStatus.completed


def test_schedule_uses_local_day_and_includes_overnight_events(database):
    now = datetime(2030, 5, 1, 20, tzinfo=UTC)  # May 2 in Kolkata
    with Session(get_engine()) as session:
        user = session.scalar(select(User))
        for title, start, end, all_day in [
            ("Overnight", datetime(2030, 5, 1, 17), datetime(2030, 5, 1, 20), False),
            ("Morning", datetime(2030, 5, 2, 4), datetime(2030, 5, 2, 5), False),
            (
                "Whole day",
                datetime(2030, 5, 1, 18, 30),
                datetime(2030, 5, 2, 18, 30),
                True,
            ),
            ("Tomorrow", datetime(2030, 5, 2, 18, 30), datetime(2030, 5, 2, 19), False),
        ]:
            session.add(
                Event(
                    user_id=user.id,
                    title=title,
                    start_at=start,
                    end_at=end,
                    all_day=all_day,
                )
            )
        session.commit()
        reply = daily_view(session, "schedule", now)
        assert "Thu 02 May 2030 (Asia/Kolkata)" in reply
        assert "01 May 10:30 PM – 01:30 AM: Overnight" in reply
        assert "09:30 AM – 10:30 AM: Morning" in reply
        assert "All day: Whole day" in reply
        assert "Tomorrow" not in reply


def test_today_includes_scheduled_tasks_and_effective_reminder_times(database):
    now = datetime(2030, 5, 1, 20, tzinfo=UTC)
    with Session(get_engine()) as session:
        user = session.scalar(select(User))
        due = Task(user_id=user.id, title="Due task", deadline=datetime(2030, 5, 1, 19))
        session.add_all(
            [
                due,
                Task(
                    user_id=user.id,
                    title="Scheduled task",
                    scheduled_start=datetime(2030, 5, 2, 8),
                    scheduled_end=datetime(2030, 5, 2, 9),
                ),
                Task(
                    user_id=user.id,
                    title="Finished task",
                    status=TaskStatus.completed,
                    deadline=datetime(2030, 5, 2, 8),
                ),
                Task(
                    user_id=user.id,
                    title="Next day task",
                    deadline=datetime(2030, 5, 2, 18, 30),
                ),
            ]
        )
        session.flush()
        session.add_all(
            [
                Reminder(
                    user_id=user.id,
                    task_id=due.id,
                    title="Snoozed today",
                    scheduled_at=datetime(2030, 5, 1, 4),
                    snoozed_until=datetime(2030, 5, 2, 4),
                    status=ReminderStatus.snoozed,
                ),
                Reminder(
                    user_id=user.id,
                    task_id=due.id,
                    title="Snoozed tomorrow",
                    scheduled_at=datetime(2030, 5, 2, 4),
                    snoozed_until=datetime(2030, 5, 3, 4),
                    status=ReminderStatus.snoozed,
                ),
                Reminder(
                    user_id=user.id,
                    task_id=due.id,
                    title="Cancelled reminder",
                    scheduled_at=datetime(2030, 5, 2, 4),
                    status=ReminderStatus.cancelled,
                ),
            ]
        )
        session.commit()
        reply = daily_view(session, "today", now)
        assert "Due task — due 12:30 AM" in reply
        assert "Scheduled task — scheduled 01:30 PM – 02:30 PM" in reply
        assert "09:30 AM: Snoozed today [snoozed]" in reply
        for excluded in (
            "Finished task",
            "Next day task",
            "Snoozed tomorrow",
            "Cancelled reminder",
        ):
            assert excluded not in reply


def test_done_picker_paginates_and_ignores_stale_cancelled_tasks(database):
    with Session(get_engine()) as session:
        user = session.scalar(select(User))
        session.add_all([Task(user_id=user.id, title=f"Task {i}") for i in range(12)])
        cancelled = Task(
            user_id=user.id, title="Cancelled", status=TaskStatus.cancelled
        )
        session.add(cancelled)
        session.commit()
        _, markup = done_picker(session)
        buttons = [button for row in markup.inline_keyboard for button in row]
        assert (
            len(
                [
                    button
                    for button in buttons
                    if button.callback_data.startswith("finish:")
                ]
            )
            == 10
        )
        assert buttons[-1].callback_data == "donepage:10"
        _, second_page = done_picker(session, 10)
        assert (
            sum(
                button.callback_data.startswith("finish:")
                for row in second_page.inline_keyboard
                for button in row
            )
            == 2
        )
        task_id = int(buttons[0].callback_data.split(":")[1])
        assert "Marked done" in complete_task(session, task_id)
        assert "Already completed" in complete_task(session, task_id)
        with pytest.raises(ValueError, match="cancelled"):
            complete_task(session, cancelled.id)
        _, refreshed = done_picker(session)
        assert all(
            f"finish:{task_id}:" not in button.callback_data
            for row in refreshed.inline_keyboard
            for button in row
        )


def test_diaryshow_timezone_pagination_empty_and_ownership(database):
    now = datetime(2030, 5, 1, 20, tzinfo=UTC)
    day = date(2030, 5, 2)
    body = "First entry <keep literal>\n\n" + "😀" * 3100
    with Session(get_engine()) as session:
        user = session.scalar(select(User))
        other = User(username="other", display_name="Other", timezone="UTC")
        session.add(other)
        session.flush()
        session.add_all(
            [
                ThoughtPage(user_id=user.id, entry_date=day, body=body),
                ThoughtPage(
                    user_id=other.id, entry_date=day + timedelta(days=1), body="Private"
                ),
            ]
        )
        session.commit()
        _, choices = diaryshow_picker(session, now)
        assert choices.inline_keyboard[0][0].callback_data == "diaryshow:2030-05-02:0"
        assert choices.inline_keyboard[1][0].callback_data == "diaryshow:2030-05-03:0"
        chunks = []
        for index in range(3):
            text, markup = diary_view(session, day, index)
            assert "02 May 2030" in text
            assert len(text.encode("utf-16-le")) // 2 < 4096
            chunks.append(text.split("\n\n", 1)[1])
            if index < 2:
                assert markup.inline_keyboard[0][-1].text == "Next"
        assert "".join(chunks) == body
        empty, markup = diary_view(session, day + timedelta(days=1))
        assert "No diary entries" in empty and "Private" not in empty
        assert markup is None
        assert (
            session.scalar(
                select(ThoughtPage).where(ThoughtPage.user_id == user.id)
            ).body
            == body
        )


@pytest.mark.parametrize("command", ["/diaryshow", "/diaryshow tomorrow"])
def test_diaryshow_command_and_callback_are_read_only(database, monkeypatch, command):
    monkeypatch.setenv("TELEGRAM_ALLOWED_CHAT_IDS", "123")
    monkeypatch.setenv("TELEGRAM_ALLOWED_USER_IDS", "123")
    get_settings.cache_clear()
    replies, edits, answers = [], [], []

    async def reply(text, **kwargs):
        replies.append((text, kwargs))

    async def edit(text, **kwargs):
        edits.append((text, kwargs))

    async def answer(text=None, **kwargs):
        answers.append(text)

    with Session(get_engine()) as session:
        user = session.scalar(select(User))
        session.add(
            ThoughtPage(
                user_id=user.id, entry_date=date(2030, 5, 3), body="Tomorrow's plans"
            )
        )
        session.commit()
    update = SimpleNamespace(
        effective_chat=SimpleNamespace(id=123, type="private"),
        effective_user=SimpleNamespace(id=123),
        effective_message=SimpleNamespace(
            text=command,
            date=datetime(2030, 5, 1, 20, tzinfo=UTC),
            reply_text=reply,
            reply_to_message=SimpleNamespace(
                text=bot.thought_prompt(date(2030, 5, 3)),
                from_user=SimpleNamespace(id=555),
            ),
        ),
    )
    context = SimpleNamespace(bot=SimpleNamespace(id=555))
    asyncio.run(on_message(update, context))
    if command == "/diaryshow":
        assert (
            replies[-1][1]["reply_markup"].inline_keyboard[1][0].callback_data
            == "diaryshow:2030-05-03:0"
        )
    else:
        assert "Tomorrow's plans" in replies[-1][0]
    update.callback_query = SimpleNamespace(
        data="diaryshow:2030-05-03:0",
        answer=answer,
        edit_message_text=edit,
        message=SimpleNamespace(text="Choose a day"),
    )
    update.effective_user.id = 999
    asyncio.run(on_callback(update, context))
    assert answers[-1] == "Not authorized" and edits == []
    update.effective_user.id = 123
    asyncio.run(on_callback(update, context))
    assert "Tomorrow's plans" in edits[-1][0]
    update.callback_query.message.text = edits[-1][0]
    asyncio.run(on_callback(update, context))
    assert len(edits) == 1
    with Session(get_engine()) as session:
        assert session.scalar(select(ThoughtPage)).body == "Tomorrow's plans"
        assert session.scalar(select(Task)) is None
        assert len(session.scalars(select(ThoughtPage)).all()) == 1


def test_think_date_choices_and_append_replay(database):
    now = datetime(2030, 5, 1, 20, tzinfo=UTC)
    with Session(get_engine()) as session:
        user = session.scalar(select(User))
        _, choices = think_picker(session, now)
        assert choices.inline_keyboard[0][0].callback_data == "think:2030-05-02"
        assert choices.inline_keyboard[1][0].callback_data == "think:2030-05-03"
        assert select_thought_date(session, "2030-05-10", now) == date(2030, 5, 10)
        assert select_thought_date(session, "today", now) == date(2030, 5, 2)
        assert select_thought_date(session, "tomorrow", now) == date(2030, 5, 3)
        with pytest.raises(ValueError, match="YYYY-MM-DD"):
            select_thought_date(session, "05/10/2030", now)
        session.add(
            ThoughtPage(
                user_id=user.id, entry_date=date(2030, 5, 3), body="Existing note"
            )
        )
        session.commit()
        save_thought(
            session, date(2030, 5, 3), "New thought\nSecond line", "bot:chat:1"
        )
        save_thought(
            session, date(2030, 5, 3), "New thought\nSecond line", "bot:chat:1"
        )
        page = session.scalar(select(ThoughtPage))
        assert page.body == "• Existing note\n• New thought\n• Second line"
        assert session.scalar(select(Task)) is None


def test_think_callback_prompts_and_reply_saves_without_runtime_state(
    database, monkeypatch
):
    monkeypatch.setenv("TELEGRAM_ALLOWED_CHAT_IDS", "123")
    monkeypatch.setenv("TELEGRAM_ALLOWED_USER_IDS", "123")
    get_settings.cache_clear()
    replies = []

    async def reply(text, **kwargs):
        replies.append((text, kwargs))

    async def answer(*args, **kwargs):
        pass

    update = SimpleNamespace(
        effective_chat=SimpleNamespace(id=123, type="private"),
        effective_user=SimpleNamespace(id=123),
        callback_query=SimpleNamespace(
            data="think:2030-05-03",
            answer=answer,
            message=SimpleNamespace(reply_text=reply),
        ),
    )
    asyncio.run(on_callback(update, None))
    assert replies[-1][1]["reply_markup"].force_reply is True
    prompt = replies[-1][0]
    update.effective_message = SimpleNamespace(
        text="My diary entry",
        message_id=42,
        reply_text=reply,
        reply_to_message=SimpleNamespace(
            text=prompt, from_user=SimpleNamespace(id=555)
        ),
    )
    # No in-memory conversation state is required, including after a restart.
    for _ in range(2):
        asyncio.run(on_message(update, SimpleNamespace(bot=SimpleNamespace(id=555))))
    with Session(get_engine()) as session:
        page = session.scalar(select(ThoughtPage))
        assert page.entry_date == date(2030, 5, 3)
        assert page.body == "• My diary entry"
        assert session.scalar(select(Task)) is None


def test_done_callback_rechecks_authorization_before_completing(database, monkeypatch):
    monkeypatch.setenv("TELEGRAM_ALLOWED_CHAT_IDS", "123")
    monkeypatch.setenv("TELEGRAM_ALLOWED_USER_IDS", "123")
    get_settings.cache_clear()
    with Session(get_engine()) as session:
        user = session.scalar(select(User))
        task = Task(user_id=user.id, title="Pick me")
        session.add(task)
        session.commit()
        task_id = task.id
    answers, edits = [], []

    async def answer(text=None, **kwargs):
        answers.append(text)

    async def edit(text, **kwargs):
        edits.append(text)

    update = SimpleNamespace(
        effective_chat=SimpleNamespace(id=123, type="private"),
        effective_user=SimpleNamespace(id=999),
        callback_query=SimpleNamespace(
            data=f"finish:{task_id}:0", answer=answer, edit_message_text=edit
        ),
    )
    asyncio.run(on_callback(update, None))
    assert answers == ["Not authorized"]
    with Session(get_engine()) as session:
        assert session.get(Task, task_id).status == TaskStatus.inbox
    update.effective_user.id = 123
    asyncio.run(on_callback(update, None))
    assert "No open tasks" in edits[-1]
    with Session(get_engine()) as session:
        assert session.get(Task, task_id).status == TaskStatus.completed


@pytest.mark.parametrize(
    "phrase",
    [
        "tomorrow 20:00",
        "tom 20:00",
        "2026-11-05 20:00",
        "2026-11-05 8 PM",
    ],
)
def test_telegram_date_fields_accept_exact_and_relative_times(phrase):
    assert parse_when(phrase, "Asia/Kolkata", datetime(2026, 11, 4, 6, tzinfo=UTC)) == (
        datetime(2026, 11, 5, 14, 30, tzinfo=UTC)
    )


def test_dates_guide_has_navigation_and_copyable_examples(monkeypatch):
    monkeypatch.setenv("TELEGRAM_ALLOWED_CHAT_IDS", "123")
    monkeypatch.setenv("TELEGRAM_ALLOWED_USER_IDS", "123")
    get_settings.cache_clear()
    replies, edits = [], []

    async def reply(text, **kwargs):
        replies.append((text, kwargs))

    async def answer(*args, **kwargs):
        pass

    async def edit(text, **kwargs):
        edits.append((text, kwargs))

    update = SimpleNamespace(
        effective_chat=SimpleNamespace(id=123, type="private"),
        effective_user=SimpleNamespace(id=123),
        effective_message=SimpleNamespace(text="/dates", reply_text=reply),
    )
    asyncio.run(on_message(update, None))
    assert "YYYY-MM-DD" in replies[-1][0]
    assert "2026-11-05 20:00" in replies[-1][0]
    assert "tomorrow 20:00" in replies[-1][0]
    assert any(
        button.callback_data == "guide:task"
        for row in replies[-1][1]["reply_markup"].inline_keyboard
        for button in row
    )
    update.callback_query = SimpleNamespace(
        data="guide:task",
        answer=answer,
        edit_message_text=edit,
        message=SimpleNamespace(text=help_text("dates")),
    )
    asyncio.run(on_callback(update, None))
    assert "1. Type /addtask" in edits[-1][0]
    assert "priority:" in edits[-1][0]


@pytest.mark.parametrize(
    ("command", "expected_date"),
    [
        ("/think 2026-11-05", "2026-11-05"),
        ("/think tomorrow", "2026-10-24"),
    ],
)
def test_exact_diary_date_prompt_uses_sent_day(
    database, monkeypatch, command, expected_date
):
    monkeypatch.setenv("TELEGRAM_ALLOWED_CHAT_IDS", "123")
    monkeypatch.setenv("TELEGRAM_ALLOWED_USER_IDS", "123")
    get_settings.cache_clear()
    replies = []

    async def reply(text, **kwargs):
        replies.append((text, kwargs))

    update = SimpleNamespace(
        effective_chat=SimpleNamespace(id=123, type="private"),
        effective_user=SimpleNamespace(id=123),
        effective_message=SimpleNamespace(
            text=command,
            date=datetime(2026, 10, 23, 6, tzinfo=UTC),
            reply_text=reply,
        ),
    )
    asyncio.run(on_message(update, None))
    assert f"ThoughtBox diary for {expected_date}" in replies[-1][0]
    assert replies[-1][1]["reply_markup"].force_reply is True
    with Session(get_engine()) as session:
        assert session.scalar(select(ThoughtPage)) is None
        assert session.scalar(select(Task)) is None
