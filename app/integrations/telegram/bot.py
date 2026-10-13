"""Run the optional Telegram bot as a separate process."""

import re
from datetime import UTC, datetime, time, timedelta
from urllib.parse import quote
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db import get_engine, utc_now
from app.models import CaptureRecord, Reminder, Task, TaskStatus, User
from app.repositories import UserRepository
from app.routes.capture import capture_text, undo
from app.services import TaskService
from app.services.reminder_service import ReminderService
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import (
    Application,
    ApplicationBuilder,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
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
    match = re.match(r"^/(task|remind|event)(?:@\w+)?(?:\s+|$)", text, re.I)
    if not match:
        return text
    content = text[match.end() :].strip()
    if not content:
        raise ValueError(f"Add text after /{match.group(1).lower()}")
    kind = {"remind": "reminder"}.get(match.group(1).lower(), match.group(1).lower())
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
    url = item_url(record, settings)
    if url:
        buttons.append(InlineKeyboardButton("Open", url=url))
    rows = [buttons[:2], buttons[2:4]]
    if url:
        rows.append(buttons[4:])
    return InlineKeyboardMarkup(rows)


def confirmation(session: Session, record: CaptureRecord, preview) -> str:
    kind = record.kind
    title = preview.title if not preview.ambiguities else record.raw_text.strip()[:500]
    lines = [f"Added {kind}: {title}"]
    when = preview.deadline or preview.scheduled_start or preview.reminder_at
    if when and not preview.ambiguities:
        user = session.get(User, record.user_id)
        lines.append(
            when.astimezone(ZoneInfo(user.timezone)).strftime("%a %d %b, %I:%M %p")
        )
    if kind == "task" and not preview.ambiguities:
        lines.append(f"Priority: {preview.priority.title()}")
        if preview.tags:
            lines.append(" ".join(f"#{tag}" for tag in preview.tags))
    if preview.ambiguities:
        lines.append("Saved original text to Inbox for review.")
        lines.extend(preview.ambiguities)
    return "\n".join(lines)


def capture_message(
    session: Session, text: str, settings: Settings
) -> tuple[str, InlineKeyboardMarkup]:
    user = session.scalar(select(User).where(User.username == "local"))
    if user is None:
        raise ValueError("Local user is not initialized")
    result = capture_text(
        session, user, command_text(text), "telegram", True, original_text=text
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
    try:
        with Session(get_engine()) as session:
            reply, buttons = capture_message(session, message.text, settings)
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
        action, token = query.data.split(":", 1)
        if not re.fullmatch(r"[0-9a-f]{32}", token):
            raise ValueError("Invalid action")
        with Session(get_engine()) as session:
            result = apply_action(session, action, token)
        await query.answer(result, show_alert=True)
        await query.edit_message_reply_markup(reply_markup=None)
    except (ValueError, LookupError) as error:
        await query.answer(str(error), show_alert=True)


def build_application(settings: Settings) -> Application:
    if not settings.enable_telegram:
        raise ValueError("Enable Telegram with ENABLE_TELEGRAM=true")
    if not settings.telegram_bot_token:
        raise ValueError("TELEGRAM_BOT_TOKEN is required")
    if not ids(settings.telegram_allowed_chat_ids):
        raise ValueError("TELEGRAM_ALLOWED_CHAT_IDS is required")
    ids(settings.telegram_allowed_user_ids)
    application = ApplicationBuilder().token(settings.telegram_bot_token).build()
    for name in ("task", "remind", "event"):
        application.add_handler(CommandHandler(name, on_message))
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_message))
    application.add_handler(CallbackQueryHandler(on_callback))
    return application


def ensure_local_user(settings: Settings) -> None:
    with Session(get_engine()) as session:
        UserRepository(session).local_user(settings.default_timezone)
        session.commit()


def main() -> None:
    settings = get_settings()
    application = build_application(settings)
    ensure_local_user(settings)
    if settings.telegram_mode == "polling":
        application.run_polling(drop_pending_updates=False)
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
