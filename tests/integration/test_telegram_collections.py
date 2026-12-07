import asyncio
from datetime import UTC, date, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db import Base, get_engine
from app.integrations.telegram import bot
from app.integrations.telegram.commands import COMMANDS, help_text
from app.integrations.telegram.views import daily_view
from app.models import Event, Project, Reminder, Task, TaskList, TaskStatus, User
from app.repositories import UserRepository


@pytest.fixture
def database(tmp_path, monkeypatch):
    monkeypatch.setenv(
        "DATABASE_URL", f"sqlite:///{(tmp_path / 'collections.db').as_posix()}"
    )
    get_settings.cache_clear()
    get_engine.cache_clear()
    Base.metadata.create_all(get_engine())
    with Session(get_engine()) as session:
        UserRepository(session).local_user("Asia/Kolkata")
        session.commit()
    yield
    get_engine().dispose()
    get_engine.cache_clear()
    get_settings.cache_clear()


def test_create_collections_and_capture_task(database):
    with Session(get_engine()) as session:
        reply = bot.utility_command(
            session,
            "project",
            "Website launch | description=New site | start=2030-01-01 "
            "| target=2030-02-01 | status=paused",
        )
        assert "Created project: Website launch" in reply
        project = session.scalar(select(Project))
        assert project.description == "New site"
        assert project.status == "paused"
        assert project.start_date == date(2030, 1, 1)
        assert project.target_date == date(2030, 2, 1)
        reply = bot.utility_command(session, "list", "Writing")
        assert "Created list: Writing" in reply
        bot.capture_message(
            session,
            "/task Draft copy | project=Website launch | list=Writing",
            Settings(),
        )
        task = session.scalar(select(Task))
        assert task.project_id == project.id
        assert task.task_list_id == session.scalar(select(TaskList.id))
        assert "Website launch" in bot.utility_command(session, "projects", "")
        assert "Writing" in bot.utility_command(session, "lists", "")
        with pytest.raises(ValueError, match="already exists"):
            bot.utility_command(session, "project", "website LAUNCH")
        with pytest.raises(ValueError, match="already exists"):
            bot.utility_command(session, "list", "writing")


@pytest.mark.parametrize(
    "kind,argument",
    [
        ("project", " | description=Missing name"),
        ("project", "x" * 256),
        ("project", "Bad | target=tomorrow"),
        ("project", "Bad | start=2030-02-01 | target=2030-01-01"),
        ("project", "Bad | status=unknown"),
        ("project", "Bad | description=First | description=Second"),
        ("project", "Bad | unknown=value"),
        ("list", "Bad | description=Unsupported"),
    ],
)
def test_invalid_collection_does_not_save(database, kind, argument):
    with Session(get_engine()) as session:
        with pytest.raises(ValueError):
            bot.utility_command(session, kind, argument)
        assert session.scalar(select(Project)) is None
        assert session.scalar(select(TaskList)) is None


@pytest.mark.parametrize("kind", ["project", "list"])
def test_collection_routing_requires_authorization(database, monkeypatch, kind):
    monkeypatch.setattr(
        bot,
        "get_settings",
        lambda: Settings(
            telegram_allowed_chat_ids="123",
            telegram_allowed_user_ids="123",
        ),
    )
    reply = AsyncMock()
    update = SimpleNamespace(
        effective_chat=SimpleNamespace(id=123, type="private"),
        effective_user=SimpleNamespace(id=999),
        effective_message=SimpleNamespace(text=f"/{kind} New name", reply_text=reply),
    )
    asyncio.run(bot.on_message(update, None))
    reply.assert_not_awaited()
    update.effective_user.id = 123
    update.effective_message.text = f"/{kind}"
    asyncio.run(bot.on_message(update, None))
    assert reply.call_args.args[0] == help_text(kind)
    update.effective_message.text = f"/{kind}@ThoughtboxBot New name"
    asyncio.run(bot.on_message(update, None))
    assert f"Created {kind}: New name" in reply.call_args.args[0]
    with Session(get_engine()) as session:
        assert session.scalar(select(Task)) is None
        model = Project if kind == "project" else TaskList
        item = session.scalar(select(model))
        assert item.user_id == session.scalar(select(User.id))


def test_register_complete_menu_for_allowed_chats(monkeypatch):
    monkeypatch.setattr(
        bot,
        "get_settings",
        lambda: Settings(
            telegram_allowed_chat_ids="123,-456",
        ),
    )
    telegram = SimpleNamespace(
        set_my_commands=AsyncMock(),
        set_chat_menu_button=AsyncMock(),
    )
    asyncio.run(bot.register_commands(SimpleNamespace(bot=telegram)))
    calls = telegram.set_my_commands.call_args_list
    assert {call.kwargs["scope"].chat_id for call in calls} == {123, -456}
    assert all(call.args[0] == COMMANDS for call in calls)
    telegram.set_chat_menu_button.assert_awaited_once()
    assert telegram.set_chat_menu_button.call_args.kwargs["chat_id"] == 123
    settings = Settings(
        enable_telegram=True,
        telegram_bot_token="123:test",
        telegram_allowed_chat_ids="123",
    )
    application = bot.build_application(settings)
    registered = [
        command
        for handler in application.handlers[0]
        if hasattr(handler, "commands")
        for command in handler.commands
    ]
    assert sorted(registered) == sorted(["start", *[name for name, _ in COMMANDS]])
    assert all(f"/{name}" in help_text() for name, _ in COMMANDS)


def test_renamed_commands_create_and_show_items(database, monkeypatch):
    settings = Settings(telegram_allowed_chat_ids="123")
    monkeypatch.setattr(bot, "get_settings", lambda: settings)
    reply = AsyncMock()
    update = SimpleNamespace(
        effective_chat=SimpleNamespace(id=123, type="private"),
        effective_user=SimpleNamespace(id=123),
        effective_message=SimpleNamespace(text="", reply_text=reply),
    )
    for command, expected in [
        ("/addproject Website", "Created project: Website"),
        ("/addlist Writing", "Created list: Writing"),
        ("/showprojects", "Website"),
        ("/showlists", "Writing"),
        ("/showdiary", "Which ThoughtBox diary page"),
        ("/showdiary today", "ThoughtBox"),
        ("/showdiary tomorrow", "ThoughtBox"),
    ]:
        update.effective_message.text = command
        asyncio.run(bot.on_message(update, None))
        assert expected in reply.call_args.args[0]
    with Session(get_engine()) as session:
        bot.capture_message(
            session,
            "/addtask Draft copy | project=Website | list=Writing "
            "| due=2030-05-02 17:00",
            settings,
        )
        bot.capture_message(
            session,
            "/addreminder Call home | at=2030-05-02 18:00",
            settings,
        )
        assert session.scalar(select(Reminder)).title == "Call home"
        task = session.scalar(select(Task).where(Task.title == "Draft copy"))
        assert task.project_id is not None and task.task_list_id is not None
    update.effective_message.text = "/addtask@ThoughtBoxBot Buy groceries"
    asyncio.run(bot.on_message(update, None))
    assert "Added task: Buy groceries" in reply.call_args.args[0]
    update.effective_message.text = "/addreminder Call family tomorrow 8 PM"
    asyncio.run(bot.on_message(update, None))
    assert "Added reminder:" in reply.call_args.args[0]
    assert bot.command_text("/addtask Test") == "task: Test"
    assert bot.command_text("/addreminder Test") == "reminder: Test"


def test_showtasks_includes_all_live_titles_and_local_dates(database):
    with Session(get_engine()) as session:
        user = session.scalar(select(User))
        outsider = User(username="outsider", display_name="Other")
        session.add(outsider)
        session.flush()
        session.add_all(
            [Task(user_id=user.id, title=f"Open task {index}") for index in range(15)]
        )
        session.add_all(
            [
                Task(
                    user_id=user.id,
                    title="Dated task",
                    deadline=datetime(2030, 5, 2, 10),
                    scheduled_start=datetime(2030, 5, 2, 8),
                    scheduled_end=datetime(2030, 5, 2, 9),
                ),
                Task(user_id=user.id, title="Finished", status=TaskStatus.completed),
                Task(user_id=user.id, title="Cancelled", status=TaskStatus.cancelled),
                Task(user_id=outsider.id, title="Private task"),
            ]
        )
        session.commit()
        text = bot.utility_command(session, "showtasks", "")
        assert all(f"Open task {index}" in text for index in range(15))
        assert "Dated task" in text and "Asia/Kolkata" in text
        assert "Due: 02 May 2030 03:30 PM" in text
        assert "Start: 02 May 2030 01:30 PM" in text
        assert "End: 02 May 2030 02:30 PM" in text
        assert "No date set" in text
        assert not any(
            title in text for title in ["Finished", "Cancelled", "Private task"]
        )


def test_schedule_shows_chronological_overview_before_groups(database):
    with Session(get_engine()) as session:
        user = session.scalar(select(User))
        task = Task(
            user_id=user.id,
            title="Write report",
            scheduled_start=datetime(2030, 5, 2, 8),
            scheduled_end=datetime(2030, 5, 2, 9),
            deadline=datetime(2030, 5, 2, 12),
        )
        session.add_all(
            [
                task,
                Event(
                    user_id=user.id,
                    title="Team meeting",
                    start_at=datetime(2030, 5, 2, 7),
                    end_at=datetime(2030, 5, 2, 8),
                ),
                Event(
                    user_id=user.id,
                    title="Holiday",
                    all_day=True,
                    start_at=datetime(2030, 5, 1, 18, 30),
                    end_at=datetime(2030, 5, 2, 18, 30),
                ),
                Reminder(
                    user_id=user.id,
                    task=task,
                    title="Follow up",
                    scheduled_at=datetime(2030, 5, 2, 6),
                    snoozed_until=datetime(2030, 5, 2, 10),
                ),
                Task(
                    user_id=user.id,
                    title="Submit invoice",
                    deadline=datetime(2030, 5, 2, 11),
                ),
            ]
        )
        session.commit()
        text = daily_view(session, "schedule", datetime(2030, 5, 1, 20, tzinfo=UTC))
        overview, grouped = text.split("By type:")
        titles = [
            "Holiday",
            "Team meeting",
            "Write report",
            "Follow up",
            "Submit invoice",
        ]
        positions = [overview.index(title) for title in titles]
        assert positions == sorted(positions)
        for title in titles:
            assert overview.count(title) == 1
            assert grouped.count(title) == 1
        assert "03:30 PM: Reminder" in overview
        assert (
            grouped.index("Tasks:")
            < grouped.index("Reminders:")
            < grouped.index("Events:")
        )


def test_empty_schedule_has_overview_and_groups(database):
    with Session(get_engine()) as session:
        text = daily_view(session, "schedule", datetime(2030, 5, 1, 20, tzinfo=UTC))
        assert "Day in order:\nNothing scheduled today.\n\nBy type:" in text
        assert "No tasks due or scheduled today." in text
        assert "No reminders today." in text
        assert "No events today." in text


def test_schedule_combines_all_today_items_in_local_time(database):
    with Session(get_engine()) as session:
        user = session.scalar(select(User))
        for index in range(20):
            task = Task(
                user_id=user.id,
                title=f"Today task {index}",
                deadline=datetime(2030, 5, 2, 10),
            )
            session.add_all(
                [
                    task,
                    Reminder(
                        user_id=user.id,
                        task=task,
                        title=f"Today reminder {index}",
                        scheduled_at=datetime(2030, 5, 2, 11),
                    ),
                    Event(
                        user_id=user.id,
                        title=f"Today event {index}",
                        start_at=datetime(2030, 5, 2, 12),
                        end_at=datetime(2030, 5, 2, 13),
                    ),
                ]
            )
        session.add_all(
            [
                Event(
                    user_id=user.id,
                    title="Deleted event",
                    sync_status="deleted",
                    start_at=datetime(2030, 5, 2, 12),
                    end_at=datetime(2030, 5, 2, 13),
                ),
                Task(
                    user_id=user.id,
                    title="Tomorrow task",
                    deadline=datetime(2030, 5, 3, 10),
                ),
            ]
        )
        session.commit()
        text = daily_view(session, "schedule", datetime(2030, 5, 1, 20, tzinfo=UTC))
        assert "Thu 02 May 2030 (Asia/Kolkata)" in text
        for kind in ["task", "reminder", "event"]:
            assert all(f"Today {kind} {index}" in text for index in range(20))
        assert "due 03:30 PM" in text
        assert "04:30 PM: Today reminder" in text
        assert "05:30 PM – 06:30 PM: Today event" in text
        assert "Deleted event" not in text and "Tomorrow task" not in text
        reply = AsyncMock()
        asyncio.run(bot.reply_in_chunks(SimpleNamespace(reply_text=reply), text))
        assert reply.await_count > 1
        assert all(len(call.args[0]) <= 1800 for call in reply.call_args_list)
        assert "Today event 19" in reply.call_args_list[-1].args[0]
