"""Build reviewable work plans around local working hours and busy time."""

import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from dateutil.tz import resolve_imaginary
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Event, Task, TaskStatus, User
from app.services.priority_service import aware, recommendation_for, recommendations

DEFAULT_START = time(9)
DEFAULT_END = time(18)


@dataclass(frozen=True)
class ProposedBlock:
    task_id: int
    title: str
    start: datetime
    end: datetime
    score: int


def local_boundary(day: date, hour: time, timezone: str) -> datetime:
    local = datetime.combine(day, hour, ZoneInfo(timezone))
    return resolve_imaginary(local).astimezone(UTC)


def round_up(value: datetime) -> datetime:
    value = aware(value)
    rounded = value.replace(second=0, microsecond=0)
    minutes = (15 - rounded.minute % 15) % 15
    if rounded < value and minutes == 0:
        minutes = 15
    return rounded + timedelta(minutes=minutes)


def busy_intervals(
    session: Session,
    user_id: int,
    start: datetime,
    end: datetime,
    exclude_task_id: int | None = None,
) -> list[tuple[datetime, datetime]]:
    busy = []
    for event in session.scalars(select(Event).where(Event.user_id == user_id)):
        if event.sync_status == "deleted":
            continue
        first, last = aware(event.start_at), aware(event.end_at)
        if first < end and last > start:
            busy.append((first, last))
    for task in session.scalars(select(Task).where(Task.user_id == user_id)):
        if (
            task.id == exclude_task_id
            or task.status
            in {
                TaskStatus.completed,
                TaskStatus.cancelled,
            }
            or not task.scheduled_start
        ):
            continue
        first = aware(task.scheduled_start)
        last = (
            aware(task.scheduled_end)
            if task.scheduled_end
            else first + timedelta(minutes=task.estimated_minutes or 60)
        )
        if first < end and last > start:
            busy.append((first, last))
    return sorted(busy)


def first_free(
    start: datetime,
    end: datetime,
    minutes: int,
    busy: list[tuple[datetime, datetime]],
    not_before: datetime | None = None,
) -> tuple[datetime, datetime] | None:
    cursor = round_up(max(start, aware(not_before)) if not_before else start)
    duration = timedelta(minutes=minutes)
    for first, last in sorted(busy):
        if last <= cursor:
            continue
        if cursor + duration <= first:
            return cursor, cursor + duration
        cursor = round_up(max(cursor, last))
        if cursor + duration > end:
            return None
    return (cursor, cursor + duration) if cursor + duration <= end else None


def working_window(user: User, day: date) -> tuple[datetime, datetime]:
    start = user.working_hours_start or DEFAULT_START
    end = user.working_hours_end or DEFAULT_END
    return (
        local_boundary(day, start, user.timezone),
        local_boundary(day, end, user.timezone),
    )


def propose_day(
    session: Session, user: User, day: date, now: datetime | None = None
) -> list[ProposedBlock]:
    now = aware(now or datetime.now(UTC))
    start, end = working_window(user, day)
    if end <= now:
        return []
    busy = busy_intervals(session, user.id, start, end)
    proposals = []
    for item in recommendations(session, user.id, user.timezone, now):
        task = item.task
        if (
            not item.actionable
            or task.scheduled_start
            or task.parent_task_id is not None
        ):
            continue
        minutes = task.estimated_minutes or 60
        slot = first_free(start, end, minutes, busy, now)
        if not slot or (
            task.deadline
            and aware(task.deadline) >= now
            and slot[1] > aware(task.deadline)
        ):
            continue
        proposals.append(ProposedBlock(task.id, task.title, *slot, item.score))
        busy.append(slot)
    return proposals


def fingerprint(user_id: int, day: date, proposals: list[ProposedBlock]) -> str:
    payload = [
        user_id,
        day.isoformat(),
        [
            [item.task_id, item.start.isoformat(), item.end.isoformat()]
            for item in proposals
        ],
    ]
    return hashlib.sha256(
        json.dumps(payload, separators=(",", ":")).encode()
    ).hexdigest()


def next_slot(
    session: Session,
    user: User,
    task: Task,
    mode: str,
    now: datetime | None = None,
) -> tuple[datetime, datetime] | None:
    now = aware(now or datetime.now(UTC))
    if not recommendation_for(session, task, user.timezone, now).actionable:
        return None
    day = now.astimezone(ZoneInfo(user.timezone)).date()
    minutes = task.estimated_minutes or 60
    if mode == "tonight":
        windows = [
            (
                local_boundary(day, time(18), user.timezone),
                local_boundary(day, time(23), user.timezone),
            )
        ]
    elif mode == "tomorrow":
        windows = [working_window(user, day + timedelta(days=1))]
    elif mode == "next":
        windows = [
            working_window(user, day + timedelta(days=offset)) for offset in range(15)
        ]
    else:
        raise ValueError("Unknown scheduling action")
    for start, end in windows:
        if end <= now:
            continue
        slot = first_free(
            start,
            end,
            minutes,
            busy_intervals(session, user.id, start, end, task.id),
            now,
        )
        if slot and (
            not task.deadline
            or aware(task.deadline) < now
            or slot[1] <= aware(task.deadline)
        ):
            return slot
    return None
