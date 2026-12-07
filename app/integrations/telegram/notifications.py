"""Outbound alerts for explicitly scheduled Engine reminders."""

import logging
from zoneinfo import ZoneInfo

import requests
from apscheduler.schedulers.background import BackgroundScheduler
from sqlalchemy.orm import Session

from app.config import Settings
from app.models import Event, Reminder, User
from app.services.reminder_service import utc

logger = logging.getLogger(__name__)


def notification_chat(settings: Settings) -> int:
    try:
        allowed = {
            int(value.strip())
            for value in settings.telegram_allowed_chat_ids.split(",")
            if value.strip()
        }
    except ValueError:
        raise ValueError("Telegram allowlists must contain numeric IDs") from None
    chosen = settings.telegram_notification_chat_id
    if chosen is None and len(allowed) == 1:
        chosen = next(iter(allowed))
    if chosen is None or chosen not in allowed:
        raise ValueError("Set TELEGRAM_NOTIFICATION_CHAT_ID to one allowed chat ID")
    return chosen


def deliver_reminder(session: Session, reminder: Reminder, settings: Settings) -> None:
    """Mirror local reminders to one allowlisted chat; errors use durable retries."""
    if not settings.enable_telegram or not settings.telegram_reminder_alerts:
        if reminder.channel == "telegram":
            raise ValueError("Telegram reminder alerts are disabled")
        return
    user = session.get(User, reminder.user_id)
    if user is None or user.username != "local":
        if reminder.channel == "telegram":
            raise ValueError("Telegram alerts are only available for the local user")
        return
    if not settings.telegram_bot_token:
        raise ValueError("TELEGRAM_BOT_TOKEN is required for reminder alerts")
    chat_id = notification_chat(settings)
    zone = ZoneInfo(user.timezone)

    def stamp(value):
        return utc(value).astimezone(zone).strftime("%d %b %Y, %H:%M %Z")

    lines = [f"Reminder: {reminder.title}"]
    if reminder.task_id and reminder.task:
        task = reminder.task
        lines.append(f"Task: {task.title}")
        if task.deadline:
            lines.append(f"Due: {stamp(task.deadline)}")
        if task.scheduled_start:
            lines.append(f"Scheduled: {stamp(task.scheduled_start)}")
    elif reminder.event_id:
        event = session.get(Event, reminder.event_id)
        if event:
            lines.extend([f"Event: {event.title}", f"Starts: {stamp(event.start_at)}"])
            if event.location:
                lines.append(f"Location: {event.location}")
    alert_time = stamp(reminder.snoozed_until or reminder.scheduled_at)
    lines.append(f"Alert time: {alert_time}")
    # Plain text avoids interpreting user titles as Telegram markup.
    payload = {"chat_id": chat_id, "text": "\n".join(lines)[:4000]}
    try:
        response = requests.post(
            f"https://api.telegram.org/bot{settings.telegram_bot_token}/sendMessage",
            json=payload,
            timeout=15,
        )
        if not response.ok or response.json().get("ok") is not True:
            raise ValueError("Telegram rejected the reminder alert")
    except requests.RequestException:
        # Request exceptions include the secret-bearing URL. Never persist it.
        raise ValueError("Telegram reminder delivery could not connect") from None
    except (ValueError, TypeError, AttributeError):
        raise ValueError("Telegram rejected the reminder alert") from None


def start_alert_scheduler(settings: Settings) -> BackgroundScheduler | None:
    """Keep alerts running with the independent bot, even when the web app stops."""
    if not settings.enable_reminder_scheduler:
        return None
    from app.jobs.reminder_job import poll_due_reminders

    scheduler = BackgroundScheduler(timezone="UTC")
    scheduler.add_job(
        poll_due_reminders,
        "interval",
        seconds=max(5, settings.reminder_poll_seconds),
        max_instances=1,
        coalesce=True,
        misfire_grace_time=60,
    )
    scheduler.start()
    logger.info("Telegram reminder scheduler started")
    return scheduler
