"""Read-only Today and Upcoming groupings in the user's timezone."""

from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Event, Priority, Reminder, ReminderStatus, Task, TaskStatus

ACTIVE = {
    TaskStatus.inbox,
    TaskStatus.planned,
    TaskStatus.in_progress,
    TaskStatus.waiting,
    TaskStatus.blocked,
    TaskStatus.deferred,
}
PRIORITY_RANK = {
    Priority.critical: 0,
    Priority.high: 1,
    Priority.medium: 2,
    Priority.low: 3,
    Priority.someday: 4,
}


def aware(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value


def local_date(value: datetime | None, timezone: ZoneInfo) -> date | None:
    return aware(value).astimezone(timezone).date() if value else None


@dataclass(frozen=True)
class AgendaItem:
    kind: str
    title: str
    when: datetime
    label: str
    href: str | None


def today_sections(
    session: Session, user_id: int, timezone_name: str, now: datetime | None = None
) -> dict[str, list]:
    zone = ZoneInfo(timezone_name)
    now = now or datetime.now(UTC)
    today = now.astimezone(zone).date()
    tasks = list(session.scalars(select(Task).where(Task.user_id == user_id)))
    active = [task for task in tasks if task.status in ACTIVE]
    events = list(
        session.scalars(
            select(Event).where(
                Event.user_id == user_id,
                (Event.sync_status.is_(None)) | (Event.sync_status != "deleted"),
            )
        )
    )
    reminders = list(
        session.scalars(
            select(Reminder).where(
                Reminder.user_id == user_id,
                Reminder.status.in_([ReminderStatus.pending, ReminderStatus.due]),
            )
        )
    )

    def key(task: Task) -> tuple[int, datetime]:
        return (
            PRIORITY_RANK[task.manual_priority],
            aware(task.deadline) if task.deadline else datetime.max.replace(tzinfo=UTC),
        )

    scheduled = sorted(
        (task for task in active if local_date(task.scheduled_start, zone) == today),
        key=lambda task: aware(task.scheduled_start),
    )
    due = sorted(
        (task for task in active if local_date(task.deadline, zone) == today),
        key=lambda task: aware(task.deadline),
    )
    overdue = sorted(
        (task for task in active if task.deadline and aware(task.deadline) < now),
        key=lambda task: aware(task.deadline),
    )
    now_tasks = [
        task
        for task in active
        if task.status == TaskStatus.in_progress
        or (
            task.scheduled_start
            and task.scheduled_end
            and aware(task.scheduled_start) <= now < aware(task.scheduled_end)
        )
    ]
    return {
        "now": sorted(now_tasks, key=key),
        "top_priorities": sorted(
            (
                task
                for task in active
                if task.manual_priority in (Priority.critical, Priority.high)
            ),
            key=key,
        )[:5],
        "scheduled_today": scheduled,
        "due_today": due,
        "overdue": overdue,
        "upcoming_deadlines": sorted(
            (
                task
                for task in active
                if task.deadline
                and today < local_date(task.deadline, zone) <= today + timedelta(days=7)
            ),
            key=lambda task: aware(task.deadline),
        ),
        "quick_wins": sorted(
            (
                task
                for task in active
                if task.estimated_minutes is not None
                and task.estimated_minutes <= 30
                and task.status not in (TaskStatus.waiting, TaskStatus.blocked)
            ),
            key=key,
        )[:8],
        "calendar_events": sorted(
            (
                event
                for event in events
                if local_date(event.start_at, zone)
                <= today
                <= local_date(event.end_at, zone)
            ),
            key=lambda event: aware(event.start_at),
        ),
        "waiting_blocked": sorted(
            (
                task
                for task in active
                if task.status in (TaskStatus.waiting, TaskStatus.blocked)
            ),
            key=key,
        ),
        "due_reminders": sorted(
            (reminder for reminder in reminders if aware(reminder.scheduled_at) <= now),
            key=lambda reminder: aware(reminder.scheduled_at),
        ),
    }


def upcoming_groups(
    session: Session, user_id: int, timezone_name: str, now: datetime | None = None
) -> dict[str, list[AgendaItem]]:
    zone = ZoneInfo(timezone_name)
    now = now or datetime.now(UTC)
    today = now.astimezone(zone).date()
    groups: dict[str, list[AgendaItem]] = {
        "Tomorrow": [],
        "Next 7 days": [],
        "Next week": [],
        "Later": [],
    }

    def add(item: AgendaItem) -> None:
        days = (local_date(item.when, zone) - today).days
        if days == 1:
            groups["Tomorrow"].append(item)
        elif 2 <= days <= 7:
            groups["Next 7 days"].append(item)
        elif 8 <= days <= 14:
            groups["Next week"].append(item)
        elif days > 14:
            groups["Later"].append(item)

    for task in session.scalars(select(Task).where(Task.user_id == user_id)):
        if task.status not in ACTIVE:
            continue
        if task.scheduled_start:
            add(
                AgendaItem(
                    "task",
                    task.title,
                    task.scheduled_start,
                    "Scheduled work",
                    f"/tasks/{task.id}",
                )
            )
        if task.deadline:
            add(
                AgendaItem(
                    "deadline",
                    task.title,
                    task.deadline,
                    "Deadline",
                    f"/tasks/{task.id}",
                )
            )
    for event in session.scalars(
        select(Event).where(
            Event.user_id == user_id,
            (Event.sync_status.is_(None)) | (Event.sync_status != "deleted"),
        )
    ):
        add(AgendaItem("event", event.title, event.start_at, "Event", None))
    for reminder in session.scalars(
        select(Reminder).where(Reminder.user_id == user_id)
    ):
        if reminder.status in (ReminderStatus.pending, ReminderStatus.due):
            add(
                AgendaItem(
                    "reminder",
                    reminder.title,
                    reminder.scheduled_at,
                    "Reminder",
                    f"/tasks/{reminder.task_id}" if reminder.task_id else None,
                )
            )
    for items in groups.values():
        items.sort(key=lambda item: aware(item.when))
    return groups
