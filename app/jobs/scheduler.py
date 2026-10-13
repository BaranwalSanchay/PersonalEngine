"""Recurring jobs for reminders and fixed task recurrence."""

from apscheduler.schedulers.background import BackgroundScheduler

from app.config import get_settings
from app.jobs.recurrence_job import poll_recurrences
from app.jobs.reminder_job import poll_due_reminders


def start_scheduler() -> BackgroundScheduler | None:
    settings = get_settings()
    if (
        not settings.enable_reminder_scheduler
        and not settings.enable_recurrence_scheduler
    ):
        return None
    scheduler = BackgroundScheduler(timezone="UTC")
    if settings.enable_reminder_scheduler:
        scheduler.add_job(
            poll_due_reminders,
            "interval",
            seconds=max(5, settings.reminder_poll_seconds),
            id="due_reminders",
            replace_existing=True,
            max_instances=1,
            coalesce=True,
            misfire_grace_time=60,
        )
    if settings.enable_recurrence_scheduler:
        scheduler.add_job(
            poll_recurrences,
            "interval",
            hours=1,
            id="fixed_recurrence",
            replace_existing=True,
            max_instances=1,
            coalesce=True,
            misfire_grace_time=300,
        )
    scheduler.start()
    return scheduler
