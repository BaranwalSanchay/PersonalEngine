"""Daily views and small Telegram selection flows."""

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.db import utc_now
from app.models import (
    ActivityLog,
    Event,
    Reminder,
    ReminderStatus,
    Task,
    TaskStatus,
    ThoughtPage,
    User,
)
from app.services import TaskService
from telegram import InlineKeyboardButton, InlineKeyboardMarkup

PAGE_SIZE = 10
THOUGHT_PROMPT = "ThoughtBox diary for "


def local_user(session: Session) -> User:
    user = session.scalar(select(User).where(User.username == "local"))
    if user is None:
        raise ValueError("Local user is not initialized")
    return user


def aware(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value


def bounds(user: User, now: datetime | None = None):
    zone = ZoneInfo(user.timezone)
    day = (now or utc_now()).astimezone(zone).date()
    start = datetime.combine(day, time.min, zone).astimezone(UTC)
    end = datetime.combine(day + timedelta(days=1), time.min, zone).astimezone(UTC)
    return zone, day, start, end


def stamp(value: datetime, zone: ZoneInfo, day: date) -> str:
    local = aware(value).astimezone(zone)
    return local.strftime("%I:%M %p" if local.date() == day else "%d %b %I:%M %p")


def daily_view(session: Session, name: str, now: datetime | None = None) -> str:
    user = local_user(session)
    zone, day, start, end = bounds(user, now)
    heading = f"{day:%a %d %b %Y} ({user.timezone})"
    if name == "schedule":
        events = session.scalars(
            select(Event)
            .where(
                Event.user_id == user.id,
                Event.start_at < end,
                Event.end_at > start,
            )
            .order_by(Event.start_at, Event.id)
            .limit(PAGE_SIZE + 1)
        ).all()
        lines = ["Today's events — " + heading]
        for event in events[:PAGE_SIZE]:
            timing = (
                "All day"
                if event.all_day
                else (
                    f"{stamp(event.start_at, zone, day)} – "
                    f"{stamp(event.end_at, zone, day)}"
                )
            )
            lines.append(f"{timing}: {event.title[:100]}")
            if event.location:
                lines.append(f"  Location: {event.location[:80]}")
        if not events:
            lines.append("No events today.")
        if len(events) > PAGE_SIZE:
            lines.append("Showing the first 10 events; view the rest in Engine.")
        return "\n".join(lines)
    tasks = session.scalars(
        select(Task)
        .where(
            Task.user_id == user.id,
            Task.status.notin_([TaskStatus.completed, TaskStatus.cancelled]),
            or_(
                (Task.deadline >= start) & (Task.deadline < end),
                (Task.scheduled_start < end)
                & or_(
                    Task.scheduled_end > start,
                    Task.scheduled_end.is_(None) & (Task.scheduled_start >= start),
                ),
            ),
        )
        .order_by(func.coalesce(Task.scheduled_start, Task.deadline), Task.id)
        .limit(PAGE_SIZE + 1)
    ).all()
    effective = func.coalesce(Reminder.snoozed_until, Reminder.scheduled_at)
    reminders = session.scalars(
        select(Reminder)
        .where(
            Reminder.user_id == user.id,
            Reminder.status != ReminderStatus.cancelled,
            effective >= start,
            effective < end,
        )
        .order_by(effective, Reminder.id)
        .limit(PAGE_SIZE + 1)
    ).all()
    lines = ["Today — " + heading, "", "Tasks:"]
    for task in tasks[:PAGE_SIZE]:
        times = []
        if task.scheduled_start:
            scheduled = stamp(task.scheduled_start, zone, day)
            if task.scheduled_end:
                scheduled += " – " + stamp(task.scheduled_end, zone, day)
            times.append("scheduled " + scheduled)
        if task.deadline:
            times.append("due " + stamp(task.deadline, zone, day))
        lines.append(f"{task.id}: {task.title[:80]} — {'; '.join(times)}")
    if not tasks:
        lines.append("No tasks due or scheduled today.")
    if len(tasks) > PAGE_SIZE:
        lines.append("Showing the first 10 tasks; view the rest in Engine.")
    lines += ["", "Reminders:"]
    for reminder in reminders[:PAGE_SIZE]:
        when = reminder.snoozed_until or reminder.scheduled_at
        lines.append(
            f"{stamp(when, zone, day)}: {reminder.title[:80]} [{reminder.status}]"
        )
    if not reminders:
        lines.append("No reminders today.")
    if len(reminders) > PAGE_SIZE:
        lines.append("Showing the first 10 reminders; view the rest in Engine.")
    return "\n".join(lines)


def done_picker(session: Session, offset: int = 0):
    user = local_user(session)
    if not 0 <= offset <= 1000000:
        raise ValueError("Invalid task page")
    tasks = session.scalars(
        select(Task)
        .where(
            Task.user_id == user.id,
            Task.status.notin_([TaskStatus.completed, TaskStatus.cancelled]),
        )
        .order_by(Task.id.desc())
        .offset(offset)
        .limit(PAGE_SIZE + 1)
    ).all()
    if not tasks and offset:
        return done_picker(session, 0)
    if not tasks:
        return "No open tasks to complete.", None
    rows = [
        [
            InlineKeyboardButton(
                f"{task.id}: {task.title[:55]}",
                callback_data=f"finish:{task.id}:{offset}",
            )
        ]
        for task in tasks[:PAGE_SIZE]
    ]
    navigation = []
    if offset:
        navigation.append(
            InlineKeyboardButton(
                "Previous", callback_data=f"donepage:{max(0, offset - PAGE_SIZE)}"
            )
        )
    if len(tasks) > PAGE_SIZE:
        navigation.append(
            InlineKeyboardButton("Next", callback_data=f"donepage:{offset + PAGE_SIZE}")
        )
    if navigation:
        rows.append(navigation)
    return "Choose a task to mark done:", InlineKeyboardMarkup(rows)


def complete_task(session: Session, task_id: int) -> str:
    user = local_user(session)
    task = session.scalar(
        select(Task).where(Task.id == task_id, Task.user_id == user.id)
    )
    if task is None:
        raise LookupError("Task not found")
    if task.status == TaskStatus.cancelled:
        raise ValueError("This task was cancelled")
    if task.status == TaskStatus.completed:
        return f"Already completed: {task.title[:100]}"
    TaskService(session, user.id).complete(task_id)
    return f"Marked done: {task.title[:100]} (task {task.id})"


def think_picker(session: Session, now: datetime | None = None):
    user = local_user(session)
    _, today, _, _ = bounds(user, now)
    tomorrow = today + timedelta(days=1)
    return (
        "Which ThoughtBox diary page would you like to write in?",
        InlineKeyboardMarkup(
            [
                [
                    InlineKeyboardButton(
                        f"Today ({today:%d %b})", callback_data=f"think:{today}"
                    )
                ],
                [
                    InlineKeyboardButton(
                        f"Tomorrow ({tomorrow:%d %b})",
                        callback_data=f"think:{tomorrow}",
                    )
                ],
            ]
        ),
    )


def select_thought_date(
    session: Session, value: str, now: datetime | None = None
) -> date:
    _, today, _, _ = bounds(local_user(session), now)
    value = value.strip().lower()
    if value in {"today", "tod"}:
        return today
    if value in {"tomorrow", "tom"}:
        return today + timedelta(days=1)
    try:
        selected = date.fromisoformat(value)
        if selected.isoformat() != value:
            raise ValueError
        return selected
    except ValueError:
        raise ValueError(
            "Use /think today, /think tomorrow, or /think YYYY-MM-DD. "
            "Example: /think 2026-11-05"
        ) from None


def thought_prompt(day: date) -> str:
    return (
        f"{THOUGHT_PROMPT}{day.isoformat()}\n"
        "Reply to this message with your diary text. It will be appended to "
        "that page, preserving existing writing. One reply saves one entry. "
        "Use /think to write again, or /cancel to leave this prompt."
    )


def save_thought(session: Session, day: date, text: str, receipt: str) -> str:
    user = local_user(session)
    if not text.strip() or len(text) > 5000:
        raise ValueError("Enter 1–5000 characters of diary text")
    previous = session.scalar(
        select(ActivityLog.id).where(
            ActivityLog.user_id == user.id,
            ActivityLog.action == "telegram_thought_saved",
            ActivityLog.details == receipt,
        )
    )
    if previous is not None:
        return f"Already saved to ThoughtBox for {day.isoformat()}."
    page = session.scalar(
        select(ThoughtPage).where(
            ThoughtPage.user_id == user.id,
            ThoughtPage.entry_date == day,
        )
    )
    if page is None:
        page = ThoughtPage(user_id=user.id, entry_date=day, body=text)
        session.add(page)
    else:
        combined = page.body + ("\n\n" if page.body else "") + text
        if len(combined) > 200000:
            raise ValueError("This diary page is full (200,000 characters)")
        page.body = combined
    session.add(
        ActivityLog(user_id=user.id, action="telegram_thought_saved", details=receipt)
    )
    session.commit()
    return f"Saved to ThoughtBox for {day.isoformat()}. Use /think to write more."
