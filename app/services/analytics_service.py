"""Local analytics and weekly review derived from task and activity history."""

from collections import Counter
from datetime import UTC, date, datetime, timedelta
from statistics import mean
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import ActivityLog, Project, Reminder, Task, TaskStatus
from app.services.priority_service import aware

OPEN = {
    TaskStatus.inbox,
    TaskStatus.planned,
    TaskStatus.in_progress,
    TaskStatus.waiting,
    TaskStatus.blocked,
    TaskStatus.deferred,
}


def local_day(value: datetime, zone: ZoneInfo) -> date:
    return aware(value).astimezone(zone).date()


def bars(items: list[tuple[str, int]]) -> list[dict]:
    peak = max((value for _, value in items), default=0)
    return [
        {
            "label": label,
            "value": value,
            "percent": round(value / peak * 100) if peak else 0,
        }
        for label, value in items
    ]


def dashboard(
    session: Session, user_id: int, timezone: str, now: datetime | None = None
) -> dict:
    now = aware(now or datetime.now(UTC))
    zone = ZoneInfo(timezone)
    today = now.astimezone(zone).date()
    week_start = today - timedelta(days=today.weekday())
    tasks = list(session.scalars(select(Task).where(Task.user_id == user_id)))
    projects = list(session.scalars(select(Project).where(Project.user_id == user_id)))
    logs = list(
        session.scalars(select(ActivityLog).where(ActivityLog.user_id == user_id))
    )
    reminders = list(
        session.scalars(select(Reminder).where(Reminder.user_id == user_id))
    )
    completed = [
        task
        for task in tasks
        if task.completed_at and task.status == TaskStatus.completed
    ]
    active = [task for task in tasks if task.status in OPEN]
    completed_week = [
        task for task in completed if local_day(task.completed_at, zone) >= week_start
    ]
    created_week = [
        task for task in tasks if local_day(task.created_at, zone) >= week_start
    ]
    open_created_week = [task for task in created_week if task.status in OPEN]
    rate_base = len(completed_week) + len(open_created_week)
    overdue = [task for task in active if task.deadline and aware(task.deadline) < now]
    late = [
        (aware(task.completed_at) - aware(task.deadline)).total_seconds() / 3600
        for task in completed
        if task.deadline and aware(task.completed_at) > aware(task.deadline)
    ]
    estimated = [
        task
        for task in completed
        if task.estimated_minutes is not None and task.actual_minutes is not None
    ]
    reschedules = Counter(
        log.task_id
        for log in logs
        if log.action == "task_scheduled_start_changed"
        and log.details
        and not log.details.startswith("None ->")
        and log.task_id is not None
    )
    snooze_events = sum(log.action == "reminder_snoozed" for log in logs)
    delivered = sum(log.action == "reminder_sent" for log in logs)
    backlog_days = [(now - aware(task.created_at)).days for task in active]

    def breakdown(key):
        counts = Counter(
            key(task) for task in tasks if task.status != TaskStatus.cancelled
        )
        return bars(sorted(counts.items(), key=lambda item: (-item[1], item[0]))[:10])

    project_names = {project.id: project.name for project in projects}
    project_breakdown = breakdown(
        lambda task: project_names.get(task.project_id, "No project")
    )
    context_breakdown = breakdown(lambda task: task.context or "No context")
    tag_counts = Counter(
        tag.name
        for task in tasks
        if task.status != TaskStatus.cancelled
        for tag in task.tags
    )
    tag_breakdown = bars(
        sorted(tag_counts.items(), key=lambda item: (-item[1], item[0]))[:10]
    )

    days = [today - timedelta(days=offset) for offset in range(6, -1, -1)]
    daily_created = Counter(local_day(task.created_at, zone) for task in tasks)
    daily_completed = Counter(local_day(task.completed_at, zone) for task in completed)
    daily = [
        {
            "day": day.isoformat(),
            "created": daily_created[day],
            "completed": daily_completed[day],
        }
        for day in days
    ]
    daily_peak = max([1] + [max(item["created"], item["completed"]) for item in daily])
    for item in daily:
        item["created_pct"] = round(item["created"] / daily_peak * 100)
        item["completed_pct"] = round(item["completed"] / daily_peak * 100)

    weeks = [week_start - timedelta(weeks=offset) for offset in range(7, -1, -1)]
    weekly = bars(
        [
            (
                start.isoformat(),
                sum(
                    start
                    <= local_day(task.completed_at, zone)
                    < start + timedelta(days=7)
                    for task in completed
                ),
            )
            for start in weeks
        ]
    )
    overdue_trend = bars(
        [
            (
                day.isoformat(),
                sum(
                    bool(
                        task.deadline
                        and local_day(task.deadline, zone) < day
                        and local_day(task.created_at, zone) <= day
                        and (
                            not task.completed_at
                            or local_day(task.completed_at, zone) > day
                        )
                    )
                    for task in tasks
                    if task.status != TaskStatus.cancelled
                ),
            )
            for day in days
        ]
    )
    effort = [
        {
            "label": "Estimated",
            "value": sum(task.estimated_minutes for task in estimated),
        },
        {"label": "Actual", "value": sum(task.actual_minutes for task in estimated)},
    ]
    effort_peak = max(1, *(item["value"] for item in effort))
    for item in effort:
        item["percent"] = round(item["value"] / effort_peak * 100)

    hour_counts = Counter(
        aware(task.completed_at).astimezone(zone).hour for task in completed
    )
    productive_hours = bars(
        [(f"{hour:02d}:00", hour_counts[hour]) for hour in range(24)]
    )
    heatmap = Counter(
        (
            aware(task.completed_at).astimezone(zone).weekday(),
            aware(task.completed_at).astimezone(zone).hour,
        )
        for task in completed
    )
    heat_peak = max(heatmap.values(), default=0)
    heat_rows = [
        {
            "weekday": name,
            "hours": [
                {
                    "hour": hour,
                    "count": heatmap[(index, hour)],
                    "level": round(heatmap[(index, hour)] / heat_peak * 4)
                    if heat_peak
                    else 0,
                }
                for hour in range(24)
            ],
        }
        for index, name in enumerate(("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"))
    ]

    project_progress = []
    for project in projects:
        owned = [
            task
            for task in tasks
            if task.project_id == project.id and task.status != TaskStatus.cancelled
        ]
        finished = sum(task.status == TaskStatus.completed for task in owned)
        project_progress.append(
            {
                "name": project.name,
                "id": project.id,
                "total": len(owned),
                "completed": finished,
                "percent": round(finished / len(owned) * 100) if owned else 0,
            }
        )
    project_progress.sort(key=lambda item: item["name"].lower())

    review = {
        "completed": sorted(
            completed_week, key=lambda task: aware(task.completed_at), reverse=True
        ),
        "overdue": sorted(overdue, key=lambda task: aware(task.deadline)),
        "rescheduled": sorted(
            (
                (task, reschedules[task.id])
                for task in tasks
                if reschedules[task.id] >= 2
            ),
            key=lambda item: -item[1],
        ),
        "waiting": sorted(
            (
                task
                for task in active
                if task.status in {TaskStatus.waiting, TaskStatus.blocked}
                and (now - aware(task.updated_at)).days >= 7
            ),
            key=lambda task: aware(task.updated_at),
        ),
        "upcoming": sorted(
            (
                task
                for task in active
                if task.deadline
                and now <= aware(task.deadline) <= now + timedelta(days=7)
            ),
            key=lambda task: aware(task.deadline),
        ),
        "projects_progress": [
            item
            for item in project_progress
            if any(task.project_id == item["id"] for task in completed_week)
        ],
        "projects_idle": [
            item
            for item in project_progress
            if item["total"]
            and not any(
                task.project_id == item["id"]
                and task.completed_at
                and local_day(task.completed_at, zone) >= week_start
                for task in completed
            )
        ],
    }
    return {
        "completed_week": len(completed_week),
        "completion_rate": round(len(completed_week) / rate_base * 100)
        if rate_base
        else 0,
        "rate_base": rate_base,
        "overdue_count": len(overdue),
        "average_lateness_hours": round(mean(late), 1) if late else 0,
        "estimate_minutes": effort[0]["value"],
        "actual_minutes": effort[1]["value"],
        "reschedule_count": sum(reschedules.values()),
        "reminder_snooze_rate": round(snooze_events / (delivered + snooze_events) * 100)
        if delivered + snooze_events
        else 0,
        "reminder_count": len(reminders),
        "backlog_average_days": round(mean(backlog_days), 1) if backlog_days else 0,
        "backlog_age": bars(
            [
                ("0–6 days", sum(day < 7 for day in backlog_days)),
                ("7–29 days", sum(7 <= day < 30 for day in backlog_days)),
                ("30+ days", sum(day >= 30 for day in backlog_days)),
            ]
        ),
        "project_breakdown": project_breakdown,
        "context_breakdown": context_breakdown,
        "tag_breakdown": tag_breakdown,
        "daily": daily,
        "weekly": weekly,
        "overdue_trend": overdue_trend,
        "effort": effort,
        "productive_hours": productive_hours,
        "heat_rows": heat_rows,
        "project_progress": project_progress,
        "review": review,
        "week_start": week_start,
        "today": today,
    }
