"""Explainable, read-only task priority recommendations."""

from dataclasses import dataclass
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Priority, Task, TaskStatus

ACTIVE = {
    TaskStatus.inbox,
    TaskStatus.planned,
    TaskStatus.in_progress,
    TaskStatus.waiting,
    TaskStatus.blocked,
    TaskStatus.deferred,
}
MANUAL_POINTS = {
    Priority.critical: 40,
    Priority.high: 30,
    Priority.medium: 20,
    Priority.low: 10,
    Priority.someday: 0,
}


@dataclass(frozen=True)
class Factor:
    label: str
    points: int


@dataclass(frozen=True)
class Recommendation:
    task: Task
    score: int
    factors: tuple[Factor, ...]
    actionable: bool

    @property
    def reasons(self) -> str:
        positives = [factor.label for factor in self.factors if factor.points > 0]
        return " · ".join(positives[:3])


def aware(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def score_task(
    task: Task,
    now: datetime,
    timezone: str,
    unfinished_children: int = 0,
) -> Recommendation:
    """Compute a score from current facts without changing manual priority."""
    now = aware(now)
    if task.status not in ACTIVE:
        return Recommendation(
            task=task,
            score=0,
            factors=(Factor("Task is completed or cancelled", 0),),
            actionable=False,
        )
    factors = [
        Factor(
            f"Manual priority: {task.manual_priority.value}",
            MANUAL_POINTS[task.manual_priority],
        )
    ]
    if task.deadline:
        remaining = aware(task.deadline) - now
        hours = remaining.total_seconds() / 3600
        if hours < 0:
            factors.append(Factor("Past deadline", 25))
        else:
            if hours <= 24:
                factors.append(Factor("Due within 24 hours", 20))
            elif hours <= 72:
                factors.append(Factor("Due within 3 days", 12))
            elif hours <= 168:
                factors.append(Factor("Due within 7 days", 5))
            if task.estimated_minutes and hours <= task.estimated_minutes / 60:
                factors.append(Factor("Estimate exceeds time left", 20))
            elif task.estimated_minutes and hours <= task.estimated_minutes / 30:
                factors.append(Factor("Little time for estimate", 10))
    if task.scheduled_start:
        zone = ZoneInfo(timezone)
        if (
            aware(task.scheduled_start).astimezone(zone).date()
            == now.astimezone(zone).date()
        ):
            factors.append(Factor("Scheduled today", 10))
    if task.estimated_minutes is not None and 0 < task.estimated_minutes <= 30:
        factors.append(Factor("Quick win (30 minutes or less)", 5))
    if unfinished_children:
        factors.append(Factor(f"Has {unfinished_children} unfinished subtasks", -15))
    if task.status == TaskStatus.blocked:
        factors.append(Factor("Marked blocked", -25))
    elif task.status == TaskStatus.waiting:
        factors.append(Factor("Waiting on something", -12))
    total = sum(factor.points for factor in factors)
    return Recommendation(
        task=task,
        score=max(0, min(100, total)),
        factors=tuple(factors),
        actionable=task.status not in {TaskStatus.blocked, TaskStatus.waiting}
        and unfinished_children == 0,
    )


def recommendations(
    session: Session, user_id: int, timezone: str, now: datetime | None = None
) -> list[Recommendation]:
    now = now or datetime.now(UTC)
    tasks = list(session.scalars(select(Task).where(Task.user_id == user_id)))
    unfinished = {}
    for child in tasks:
        if child.parent_task_id and child.status in ACTIVE:
            unfinished[child.parent_task_id] = (
                unfinished.get(child.parent_task_id, 0) + 1
            )
    results = [
        score_task(task, now, timezone, unfinished.get(task.id, 0))
        for task in tasks
        if task.status in ACTIVE
    ]
    return sorted(
        results,
        key=lambda result: (
            not result.actionable,
            -result.score,
            aware(result.task.deadline)
            if result.task.deadline
            else datetime.max.replace(tzinfo=UTC),
            result.task.id,
        ),
    )


def recommendation_for(
    session: Session, task: Task, timezone: str, now: datetime | None = None
) -> Recommendation:
    now = now or datetime.now(UTC)
    count = session.scalars(
        select(Task.status).where(
            Task.user_id == task.user_id, Task.parent_task_id == task.id
        )
    )
    unfinished = sum(status in ACTIVE for status in count)
    return score_task(task, now, timezone, unfinished)
