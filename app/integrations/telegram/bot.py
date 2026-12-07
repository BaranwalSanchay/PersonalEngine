"""Run the optional Telegram bot as a separate process."""

import logging
import re
from datetime import UTC, date, datetime, time, timedelta
from urllib.parse import quote
from uuid import NAMESPACE_URL, UUID, uuid5
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db import get_engine, utc_now
from app.models import (
    CaptureRecord,
    Event,
    Project,
    Reminder,
    Tag,
    Task,
    TaskList,
    TaskStatus,
    User,
)
from app.repositories import UserRepository
from app.routes.capture import capture_text, undo
from app.services import TaskService
from app.services.reminder_service import ReminderService
from telegram import (
    BotCommandScopeChat,
    ForceReply,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    MenuButtonCommands,
    Update,
)
from telegram.error import TelegramError
from telegram.ext import (
    Application,
    ApplicationBuilder,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from .commands import (
    COMMANDS,
    PUBLIC_COMMANDS,
    command_name,
    create_collection,
    help_keyboard,
    help_text,
    internal_command,
    structured_capture,
)
from .views import (
    THOUGHT_PROMPT,
    active_tasks_view,
    complete_task,
    daily_view,
    diary_view,
    diaryshow_picker,
    done_picker,
    save_thought,
    select_thought_date,
    think_picker,
    thought_prompt,
)


def ids(value: str) -> set[int]:
    try:
        return {int(part.strip()) for part in value.split(",") if part.strip()}
    except ValueError as error:
        raise ValueError("Telegram allowlists must contain numeric IDs") from error


def authorized(update: Update, settings: Settings) -> bool:
    chat = update.effective_chat
    sender = update.effective_user
    chats = ids(settings.telegram_allowed_chat_ids)
    users = ids(settings.telegram_allowed_user_ids)
    return bool(
        chat
        and sender
        and chats
        and chat.id in chats
        and (not users or sender.id in users)
        and (chat.type == "private" or users)
    )


def command_text(text: str) -> str:
    match = re.match(
        r"^/(addtask|addreminder|task|remind|event)(?:@\w+)?(?:\s+|$)", text, re.I
    )
    if not match:
        return text
    content = text[match.end() :].strip()
    if not content:
        raise ValueError(f"Add text after /{match.group(1).lower()}")
    kind = command_name(text)
    kind = "reminder" if kind == "remind" else kind
    return f"{kind}: {content}"


def item_url(record: CaptureRecord, settings: Settings) -> str | None:
    base = settings.telegram_app_base_url.strip().rstrip("/")
    if not base.startswith(("https://", "http://")):
        return None
    if record.kind == "task":
        path = f"/tasks/{record.item_id}"
    elif record.kind == "reminder":
        path = f"/reminders/{record.item_id}"
    else:
        path = f"/calendar/events/{record.item_id}"
    return base + quote(path, safe="/")


def keyboard(record: CaptureRecord, settings: Settings) -> InlineKeyboardMarkup:
    token = record.undo_token
    buttons = [
        InlineKeyboardButton("Undo", callback_data=f"undo:{token}"),
        InlineKeyboardButton("Done", callback_data=f"done:{token}"),
        InlineKeyboardButton("Snooze 1h", callback_data=f"snooze:{token}"),
        InlineKeyboardButton("Tomorrow", callback_data=f"tomorrow:{token}"),
    ]
    if record.kind == "event":
        buttons = buttons[:1]
    url = item_url(record, settings)
    if url:
        buttons.append(InlineKeyboardButton("Open", url=url))
    rows = [buttons[index : index + 2] for index in range(0, len(buttons), 2)]
    return InlineKeyboardMarkup(rows)


def confirmation(session: Session, record: CaptureRecord, preview) -> str:
    kind = record.kind
    title = preview.title if not preview.ambiguities else record.raw_text.strip()[:500]
    lines = [f"Added {kind}: {title}"]
    lines.append(f"ID: {record.item_id}")
    if not preview.ambiguities:
        user = session.get(User, record.user_id)
        for label, when in (
            ("Due", preview.deadline),
            ("Start", preview.scheduled_start),
            ("Remind", preview.reminder_at),
        ):
            if when:
                formatted = when.astimezone(ZoneInfo(user.timezone)).strftime(
                    "%a %d %b, %I:%M %p"
                )
                lines.append(f"{label}: {formatted}")
        if preview.estimated_minutes:
            lines.append(f"Duration: {preview.estimated_minutes} minutes")
        if preview.project:
            lines.append(f"Project: {preview.project}")
        if preview.context:
            lines.append(f"Context: {preview.context}")
        if preview.recurrence:
            lines.append(f"Repeat: {preview.recurrence}")
        if kind == "event":
            event = session.get(Event, record.item_id)
            if event and event.location:
                lines.append(f"Location: {event.location}")
    if kind == "task" and not preview.ambiguities:
        lines.append(f"Priority: {preview.priority.title()}")
        if preview.tags:
            lines.append(" ".join(f"#{tag}" for tag in preview.tags[:10]))
            if len(preview.tags) > 10:
                lines.append(f"And {len(preview.tags) - 10} more tags.")
    if preview.ambiguities:
        lines.append("Saved original text to Inbox for review.")
        lines.extend(preview.ambiguities)
    return "\n".join(lines)


def capture_message(
    session: Session,
    text: str,
    settings: Settings,
    *,
    request_id: UUID | None = None,
    captured_at: datetime | None = None,
) -> tuple[str, InlineKeyboardMarkup]:
    user = session.scalar(select(User).where(User.username == "local"))
    if user is None:
        raise ValueError("Local user is not initialized")
    if "|" in text and text.startswith("/"):
        result = structured_capture(session, user, text, request_id, captured_at)
    else:
        result = capture_text(
            session,
            user,
            command_text(text),
            "telegram",
            True,
            original_text=text,
            request_id=request_id,
            captured_at=captured_at,
        )
    created = result["created"]
    record = session.scalar(
        select(CaptureRecord).where(
            CaptureRecord.user_id == user.id,
            CaptureRecord.undo_token == created["undo_token"],
        )
    )
    return confirmation(session, record, result["preview"]), keyboard(record, settings)


def tomorrow_at_nine(timezone: str) -> datetime:
    local = utc_now().astimezone(ZoneInfo(timezone)) + timedelta(days=1)
    return datetime.combine(local.date(), time(9), ZoneInfo(timezone)).astimezone(UTC)


def apply_action(session: Session, action: str, token: str) -> str:
    record = session.scalar(
        select(CaptureRecord).where(
            CaptureRecord.undo_token == token,
            CaptureRecord.undone_at.is_(None),
        )
    )
    if record is None:
        raise ValueError("This capture is no longer available")
    user = session.get(User, record.user_id)
    if action == "undo":
        undo(token, session)
        return "Capture undone."
    if action == "done":
        task_id = record.item_id
        if record.kind == "reminder":
            reminder = session.get(Reminder, record.item_id)
            task_id = reminder.task_id
        if record.kind == "event":
            raise ValueError("Events cannot be marked done")
        TaskService(session, user.id).complete(task_id)
        return "Marked done."
    if action in ("snooze", "tomorrow"):
        when = (
            utc_now() + timedelta(hours=1)
            if action == "snooze"
            else tomorrow_at_nine(user.timezone)
        )
        if record.kind == "reminder":
            ReminderService(session, user.id).snooze(record.item_id, when)
        elif record.kind == "task":
            task = session.scalar(
                select(Task).where(Task.id == record.item_id, Task.user_id == user.id)
            )
            if task is None or task.status in (
                TaskStatus.completed,
                TaskStatus.cancelled,
            ):
                raise ValueError("Task is closed")
            if action == "tomorrow":
                end = None
                if task.scheduled_start and task.scheduled_end:
                    end = when + (task.scheduled_end - task.scheduled_start)
                TaskService(session, user.id).update(
                    task.id, scheduled_start=when, scheduled_end=end
                )
            else:
                ReminderService(session, user.id).create(
                    title=task.title, task_id=task.id, scheduled_at=when
                )
        else:
            raise ValueError("This action applies to tasks and reminders")
        return (
            "Scheduled for tomorrow at 9 AM."
            if action == "tomorrow"
            else "Snoozed for one hour."
        )
    raise ValueError("Unknown action")


async def on_message(update: Update, _context: ContextTypes.DEFAULT_TYPE) -> None:
    settings = get_settings()
    if not authorized(update, settings):
        return
    message = update.effective_message
    if message is None or not message.text:
        return
    # A reply to our dated prompt survives process restarts and delayed delivery.
    # Verify the prompt's sender so forwarded or user-written text cannot set a date.
    reply_to = getattr(message, "reply_to_message", None)
    prompt_text = getattr(reply_to, "text", "") or ""
    sender = getattr(reply_to, "from_user", None)
    current_bot = getattr(_context, "bot", None)
    if (
        current_bot is not None
        and sender is not None
        and sender.id == current_bot.id
        and prompt_text.startswith(THOUGHT_PROMPT)
        and not message.text.startswith("/")
    ):
        try:
            selected = date.fromisoformat(
                prompt_text.splitlines()[0].removeprefix(THOUGHT_PROMPT)
            )
            message_id = getattr(message, "message_id", None)
            if message_id is None:
                raise ValueError("Could not identify the diary message")
            receipt = f"{current_bot.id}:{update.effective_chat.id}:{message_id}"
            with Session(get_engine()) as session:
                reply = save_thought(session, selected, message.text, receipt)
            await message.reply_text(reply)
        except (ValueError, LookupError) as error:
            await message.reply_text(str(error))
        return
    if message.text.startswith("/"):
        name = command_name(message.text)
        args = message.text.split(maxsplit=1)
        argument = args[1].strip() if len(args) > 1 else ""
        if name == "diaryshow":
            try:
                with Session(get_engine()) as session:
                    if argument:
                        if argument.lower() not in {"today", "tomorrow"}:
                            raise ValueError(
                                "Use /showdiary, /showdiary today, "
                                "or /showdiary tomorrow"
                            )
                        selected = select_thought_date(
                            session, argument, now=getattr(message, "date", None)
                        )
                        reply, markup = diary_view(session, selected)
                    else:
                        reply, markup = diaryshow_picker(
                            session, now=getattr(message, "date", None)
                        )
                await message.reply_text(reply, reply_markup=markup)
            except ValueError as error:
                await message.reply_text(str(error))
            return
        if name in {"help", "start", "dates"}:
            await message.reply_text(
                help_text("dates" if name == "dates" else argument),
                reply_markup=help_keyboard(),
            )
            return
        if name in {"think", "done"} and not argument:
            with Session(get_engine()) as session:
                reply, markup = (
                    think_picker(session) if name == "think" else done_picker(session)
                )
            await message.reply_text(reply, reply_markup=markup)
            return
        if name == "think":
            try:
                with Session(get_engine()) as session:
                    selected = select_thought_date(
                        session, argument, now=getattr(message, "date", None)
                    )
                await message.reply_text(
                    thought_prompt(selected),
                    reply_markup=ForceReply(
                        selective=True, input_field_placeholder="Write your diary text"
                    ),
                )
            except ValueError as error:
                await message.reply_text(str(error))
            return
        if name not in {"task", "remind", "event"}:
            try:
                with Session(get_engine()) as session:
                    reply = utility_command(session, name, argument)
                await reply_in_chunks(message, reply)
            except (ValueError, LookupError) as error:
                await message.reply_text(str(error))
            return
        if not argument:
            await message.reply_text(help_text(name), reply_markup=help_keyboard())
            return
    update_id = getattr(update, "update_id", None)
    bot_id = settings.telegram_bot_token.split(":", 1)[0]
    request_id = (
        uuid5(NAMESPACE_URL, f"telegram:{bot_id}:{update_id}")
        if update_id is not None and bot_id
        else None
    )
    try:
        with Session(get_engine()) as session:
            reply, buttons = capture_message(
                session,
                message.text,
                settings,
                request_id=request_id,
                captured_at=getattr(message, "date", None),
            )
        await message.reply_text(reply, reply_markup=buttons)
    except (ValueError, LookupError) as error:
        await message.reply_text(str(error))


async def on_callback(update: Update, _context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if query is None:
        return
    if not authorized(update, get_settings()):
        await query.answer("Not authorized", show_alert=True)
        return
    try:
        if not query.data or ":" not in query.data:
            raise ValueError("Invalid action")
        if query.data.startswith("guide:"):
            reply = help_text(query.data.split(":", 1)[1])
            await query.answer()
            if getattr(query.message, "text", None) != reply:
                await query.edit_message_text(reply, reply_markup=help_keyboard())
            return
        if query.data.startswith("think:"):
            selected = date.fromisoformat(query.data.split(":", 1)[1])
            await query.answer()
            await query.message.reply_text(
                thought_prompt(selected),
                reply_markup=ForceReply(
                    selective=True, input_field_placeholder="Write your diary text"
                ),
            )
            return
        if query.data.startswith("diaryshow:"):
            parts = query.data.split(":")
            if len(parts) != 3 or not parts[2].isdigit():
                raise ValueError("Invalid diary selection")
            selected = date.fromisoformat(parts[1])
            with Session(get_engine()) as session:
                reply, markup = diary_view(session, selected, int(parts[2]))
            await query.answer()
            if getattr(query.message, "text", None) != reply:
                await query.edit_message_text(reply, reply_markup=markup)
            return
        if query.data.startswith(("donepage:", "finish:")):
            parts = query.data.split(":")
            if parts[0] == "donepage" and len(parts) == 2 and parts[1].isdigit():
                offset, task_id = int(parts[1]), None
            elif (
                parts[0] == "finish"
                and len(parts) == 3
                and all(p.isdigit() for p in parts[1:])
            ):
                task_id, offset = int(parts[1]), int(parts[2])
            else:
                raise ValueError("Invalid task selection")
            with Session(get_engine()) as session:
                result = complete_task(session, task_id) if task_id is not None else ""
                reply, markup = done_picker(session, offset)
            await query.answer("Task completed" if result else None)
            await query.edit_message_text(
                (result + "\n\n" if result else "") + reply, reply_markup=markup
            )
            return
        action, token = query.data.split(":", 1)
        if not re.fullmatch(r"[0-9a-f]{32}", token):
            raise ValueError("Invalid action")
        with Session(get_engine()) as session:
            result = apply_action(session, action, token)
        await query.answer(result, show_alert=True)
        await query.edit_message_reply_markup(reply_markup=None)
    except (ValueError, LookupError) as error:
        await query.answer(str(error), show_alert=True)


async def reply_in_chunks(message, text: str) -> None:
    # 1,800 characters also fit Telegram's limit when every character is an emoji.
    if len(text) <= 1800:
        await message.reply_text(text)
        return
    chunk = ""
    for line in text.splitlines(keepends=True):
        if len(chunk) + len(line) > 1800 and chunk:
            await message.reply_text(chunk.rstrip())
            chunk = ""
        while len(line) > 1800:
            await message.reply_text(line[:1800])
            line = line[1800:]
        chunk += line
    if chunk:
        await message.reply_text(chunk.rstrip())


def utility_command(session: Session, name: str, argument: str) -> str:
    name = internal_command(name)
    if name in {"help", "start"}:
        return help_text(argument)
    if name == "dates":
        return help_text("dates")
    if name == "cancel":
        return "Writing cancelled. Use /think to choose a diary page again."
    if name in {"today", "schedule"}:
        return daily_view(session, name, now=utc_now())
    user = session.scalar(select(User).where(User.username == "local"))
    if user is None:
        raise ValueError("Local user is not initialized")
    if name in {"project", "list"}:
        return create_collection(session, user, name, argument)
    if name in {"projects", "lists", "tags"}:
        model = {"projects": Project, "lists": TaskList, "tags": Tag}[name]
        query = select(model).where(model.user_id == user.id)
        if model is Project:
            query = query.where(Project.archived.is_(False))
        items = session.scalars(query.order_by(model.name).limit(11)).all()
        lines = [name.title() + ":"] + [item.name for item in items[:10]]
        if not items:
            lines.append(
                f"None yet. Use /{PUBLIC_COMMANDS[name[:-1]]} NAME to create one."
                if name in {"projects", "lists"}
                else "None yet. Add tags with /addtask TITLE | tags=NAME."
            )
        if len(items) > 10:
            lines.append("Showing 10; view the rest in Engine.")
        return "\n".join(lines)
    if name == "done":
        if not argument.isdigit() or int(argument) < 1:
            raise ValueError("Use /done TASK_ID (find task IDs with /showtasks)")
        return complete_task(session, int(argument))
    if name == "think":
        return (
            "Use /think without extra text, choose Today or Tomorrow, "
            "then reply to the diary prompt."
        )
    if name == "tasks":
        return active_tasks_view(session)
    return "Unknown command. Use /help for commands and examples."


async def register_commands(application: Application) -> None:
    for chat_id in ids(get_settings().telegram_allowed_chat_ids):
        try:
            await application.bot.set_my_commands(
                COMMANDS, scope=BotCommandScopeChat(chat_id)
            )
            if chat_id > 0:  # Telegram menu buttons apply to private chats only.
                await application.bot.set_chat_menu_button(
                    chat_id=chat_id, menu_button=MenuButtonCommands()
                )
        except TelegramError as error:
            logging.getLogger(__name__).warning(
                "Could not refresh Telegram command menu: %s", type(error).__name__
            )


def build_application(settings: Settings) -> Application:
    if not settings.enable_telegram:
        raise ValueError("Enable Telegram with ENABLE_TELEGRAM=true")
    if not settings.telegram_bot_token:
        raise ValueError("TELEGRAM_BOT_TOKEN is required")
    if not ids(settings.telegram_allowed_chat_ids):
        raise ValueError("TELEGRAM_ALLOWED_CHAT_IDS is required")
    ids(settings.telegram_allowed_user_ids)
    application = (
        ApplicationBuilder()
        .token(settings.telegram_bot_token)
        .post_init(register_commands)
        .build()
    )
    # Keep Telegram's welcome command working without duplicating /help in the menu.
    application.add_handler(CommandHandler("start", on_message))
    for name, _ in COMMANDS:
        application.add_handler(CommandHandler(name, on_message))
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_message))
    application.add_handler(MessageHandler(filters.COMMAND, on_message))
    application.add_handler(CallbackQueryHandler(on_callback))
    return application


def ensure_local_user(settings: Settings) -> None:
    with Session(get_engine()) as session:
        UserRepository(session).local_user(settings.default_timezone)
        session.commit()


def main() -> None:
    from app.integrations.telegram.notifications import start_alert_scheduler

    settings = get_settings()
    if settings.telegram_mode == "relay":
        from app.integrations.telegram.relay import run_sync

        ensure_local_user(settings)
        scheduler = start_alert_scheduler(settings)
        try:
            run_sync(settings)
        finally:
            if scheduler:
                scheduler.shutdown(wait=True)
        return
    application = build_application(settings)
    ensure_local_user(settings)
    scheduler = start_alert_scheduler(settings)
    try:
        run_application(application, settings)
    finally:
        if scheduler:
            scheduler.shutdown(wait=True)


def run_application(application: Application, settings: Settings) -> None:
    if settings.telegram_mode == "polling":
        application.run_polling(drop_pending_updates=False, bootstrap_retries=-1)
    elif settings.telegram_mode == "webhook":
        if not settings.telegram_webhook_url.startswith("https://"):
            raise ValueError("TELEGRAM_WEBHOOK_URL must be HTTPS")
        if not settings.telegram_webhook_secret:
            raise ValueError("TELEGRAM_WEBHOOK_SECRET is required")
        application.run_webhook(
            listen=settings.telegram_webhook_listen,
            port=settings.telegram_webhook_port,
            webhook_url=settings.telegram_webhook_url,
            secret_token=settings.telegram_webhook_secret,
            drop_pending_updates=False,
        )
    else:
        raise ValueError("TELEGRAM_MODE must be polling or webhook")


if __name__ == "__main__":
    main()
