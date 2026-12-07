"""Calendar feed that keeps work blocks and deadlines distinct."""

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Event, Priority, Reminder, ReminderStatus, Task, TaskStatus, User

ACTIVE_STATUSES = {
    TaskStatus.inbox,
    TaskStatus.planned,
    TaskStatus.in_progress,
    TaskStatus.waiting,
    TaskStatus.blocked,
    TaskStatus.deferred,
}


def aware(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def iso(value: datetime) -> str:
    return aware(value).isoformat()


def overlaps(start: datetime, end: datetime, lower: datetime, upper: datetime) -> bool:
    return aware(start) < upper and aware(end) > lower


def calendar_items(
    session: Session,
    user_id: int,
    lower: datetime,
    upper: datetime,
    *,
    show_tasks: bool = True,
    show_deadlines: bool = True,
    show_reminders: bool = True,
    show_events: bool = True,
    show_completed: bool = False,
    project_id: int | None = None,
    tag: str = "",
    context: str = "",
    priority: str = "",
    status: str = "",
) -> list[dict]:
    items: list[dict] = []
    tasks = list(session.scalars(select(Task).where(Task.user_id == user_id)))
    if project_id is not None:
        tasks = [task for task in tasks if task.project_id == project_id]
    if tag:
        tasks = [
            task for task in tasks if tag.lower() in [t.name.lower() for t in task.tags]
        ]
    if context:
        tasks = [
            task for task in tasks if (task.context or "").lower() == context.lower()
        ]
    if priority:
        selected = Priority(priority)
        tasks = [task for task in tasks if task.manual_priority == selected]
    if status:
        selected_status = TaskStatus(status)
        tasks = [task for task in tasks if task.status == selected_status]
    if not show_completed:
        tasks = [
            task
            for task in tasks
            if task.status not in (TaskStatus.completed, TaskStatus.cancelled)
        ]
    allowed_task_ids = {task.id for task in tasks}
    for task in tasks:
        accent = task.accent_color or (
            task.project.accent_color
            if task.project and task.project.accent_color
            else "#455bd1"
        )
        if show_tasks and task.scheduled_start:
            start = aware(task.scheduled_start)
            end = (
                aware(task.scheduled_end)
                if task.scheduled_end
                else start + timedelta(minutes=task.estimated_minutes or 60)
            )
            if overlaps(start, end, lower, upper):
                items.append(
                    {
                        "id": f"task-{task.id}",
                        "title": task.title,
                        "start": iso(start),
                        "end": iso(end),
                        "backgroundColor": accent,
                        "borderColor": accent,
                        "classNames": ["calendar-work"],
                        "editable": task.status in ACTIVE_STATUSES,
                        "extendedProps": {
                            "kind": "task",
                            "taskId": task.id,
                            "itemId": task.id,
                            "completed": task.status == TaskStatus.completed,
                            "url": f"/tasks/{task.id}",
                        },
                    }
                )
        if show_deadlines and task.deadline:
            start = aware(task.deadline)
            if lower <= start < upper:
                items.append(
                    {
                        "id": f"deadline-{task.id}",
                        "title": f"Deadline · {task.title}",
                        "start": iso(start),
                        "end": iso(start + timedelta(minutes=5)),
                        "backgroundColor": "#d85f69",
                        "borderColor": "#d85f69",
                        "classNames": ["calendar-deadline"],
                        "editable": False,
                        "extendedProps": {
                            "kind": "deadline",
                            "taskId": task.id,
                            "itemId": task.id,
                            "url": f"/tasks/{task.id}",
                        },
                    }
                )
    if show_reminders:
        for reminder in session.scalars(
            select(Reminder).where(
                Reminder.user_id == user_id,
                Reminder.status.not_in(
                    (
                        ReminderStatus.cancelled,
                        ReminderStatus.acknowledged,
                        ReminderStatus.failed,
                    )
                ),
            )
        ):
            if reminder.task_id and reminder.task_id not in allowed_task_ids:
                continue
            start = aware(reminder.scheduled_at)
            if lower <= start < upper:
                href = (
                    f"/tasks/{reminder.task_id}"
                    if reminder.task_id
                    else f"/calendar/events/{reminder.event_id}"
                    if reminder.event_id
                    else None
                )
                items.append(
                    {
                        "id": f"reminder-{reminder.id}",
                        "title": f"Reminder · {reminder.title}",
                        "start": iso(start),
                        "end": iso(start + timedelta(minutes=10)),
                        "backgroundColor": "#d5a143",
                        "borderColor": "#d5a143",
                        "classNames": ["calendar-reminder"],
                        "editable": False,
                        "extendedProps": {
                            "kind": "reminder",
                            "itemId": reminder.id,
                            "url": href,
                        },
                    }
                )
    if show_events:
        user = session.get(User, user_id)
        zone = ZoneInfo(user.timezone)
        for event in session.scalars(
            select(Event).where(
                Event.user_id == user_id,
                (Event.sync_status.is_(None)) | (Event.sync_status != "deleted"),
            )
        ):
            if overlaps(event.start_at, event.end_at, lower, upper):
                items.append(
                    {
                        "id": f"event-{event.id}",
                        "title": event.title,
                        "start": aware(event.start_at)
                        .astimezone(zone)
                        .date()
                        .isoformat()
                        if event.all_day
                        else iso(event.start_at),
                        "end": aware(event.end_at).astimezone(zone).date().isoformat()
                        if event.all_day
                        else iso(event.end_at),
                        "allDay": event.all_day,
                        "backgroundColor": event.accent_color or "#2e9baa",
                        "borderColor": event.accent_color or "#2e9baa",
                        "classNames": ["calendar-event"],
                        "editable": False,
                        "extendedProps": {
                            "kind": "event",
                            "itemId": event.id,
                            "url": f"/calendar/events/{event.id}",
                        },
                    }
                )
    for item in items:
        item["color"] = item["backgroundColor"]
        item["contrastColor"] = "#fff"
    return items
