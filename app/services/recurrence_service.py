"""Bounded generation of recurring task instances."""

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from dateutil.rrule import rrulestr
from dateutil.tz import resolve_imaginary
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import utc_now
from app.models import (
    ActivityLog,
    RecurrenceRule,
    Reminder,
    ReminderStatus,
    Task,
    TaskStatus,
)

WEEKDAYS = ("MO", "TU", "WE", "TH", "FR", "SA", "SU")


def aware(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def in_zone(value: datetime, timezone: str) -> datetime:
    return aware(value).astimezone(ZoneInfo(timezone))


def to_utc(value: datetime) -> datetime:
    return resolve_imaginary(value).astimezone(UTC)


def pattern(
    kind: str,
    anchor: datetime | None,
    *,
    interval: int = 1,
    weekdays: list[str] | None = None,
    after_completion_days: int | None = None,
) -> tuple[str | None, int | None]:
    if kind == "after_completion":
        if after_completion_days is None or not 1 <= after_completion_days <= 3650:
            raise ValueError("Completion interval must be 1 to 3650 days")
        return None, after_completion_days
    if anchor is None:
        raise ValueError("Choose a recurrence start time")
    if kind == "daily":
        return "FREQ=DAILY", None
    if kind == "weekdays":
        return "FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR", None
    if kind == "selected_weekdays":
        days = (
            sorted(set(weekdays or []), key=WEEKDAYS.index)
            if all(day in WEEKDAYS for day in (weekdays or []))
            else []
        )
        if not days:
            raise ValueError("Choose at least one weekday")
        return f"FREQ=WEEKLY;BYDAY={','.join(days)}", None
    if kind == "every_n_weeks":
        if not 2 <= interval <= 52:
            raise ValueError("Week interval must be 2 to 52")
        day = WEEKDAYS[anchor.weekday()]
        return f"FREQ=WEEKLY;INTERVAL={interval};BYDAY={day}", None
    if kind == "monthly":
        return "FREQ=MONTHLY", None
    if kind == "yearly":
        return "FREQ=YEARLY", None
    raise ValueError("Choose a valid recurrence pattern")


def shifted(
    value: datetime | None, first: datetime, next_at: datetime, timezone: str
) -> datetime | None:
    if value is None:
        return None
    old_local = in_zone(value, timezone)
    first_local = in_zone(first, timezone)
    next_local = in_zone(next_at, timezone)
    day_delta = (next_local.date() - first_local.date()).days
    return to_utc(old_local + timedelta(days=day_delta))


class RecurrenceService:
    def __init__(self, session: Session, user_id: int):
        self.session = session
        self.user_id = user_id

    def get(self, rule_id: int) -> RecurrenceRule | None:
        return self.session.scalar(
            select(RecurrenceRule).where(
                RecurrenceRule.id == rule_id, RecurrenceRule.user_id == self.user_id
            )
        )

    def create(
        self,
        task_id: int,
        *,
        kind: str,
        timezone: str,
        anchor_kind: str = "deadline",
        starts_at: datetime | None = None,
        interval: int = 2,
        weekdays: list[str] | None = None,
        after_completion_days: int | None = None,
        commit: bool = True,
    ) -> RecurrenceRule:
        task = self.session.scalar(
            select(Task).where(Task.id == task_id, Task.user_id == self.user_id)
        )
        if task is None:
            raise LookupError("Task not found")
        if task.recurrence_rule_id is not None:
            raise ValueError("This task already belongs to a recurrence")
        if task.status in (TaskStatus.completed, TaskStatus.cancelled):
            raise ValueError("Choose an active task")
        try:
            ZoneInfo(timezone)
        except KeyError as error:
            raise ValueError("Unknown timezone") from error
        if anchor_kind not in ("deadline", "scheduled_start"):
            raise ValueError("Choose a deadline or scheduled start anchor")
        anchor = starts_at or getattr(task, anchor_kind)
        if anchor is not None:
            anchor = aware(anchor)
        existing_anchor = getattr(task, anchor_kind)
        if starts_at and existing_anchor and aware(existing_anchor) != anchor:
            raise ValueError("Edit the task's anchor time before repeating it")
        local_anchor = in_zone(anchor, timezone) if anchor else None
        rrule_text, completion_days = pattern(
            kind,
            local_anchor,
            interval=interval,
            weekdays=weekdays,
            after_completion_days=after_completion_days,
        )
        if rrule_text and anchor is None:
            raise ValueError("Choose a recurrence start time")
        if anchor and getattr(task, anchor_kind) is None:
            setattr(task, anchor_kind, anchor)
        rule = RecurrenceRule(
            user_id=self.user_id,
            rrule=rrule_text,
            after_completion_days=completion_days,
            timezone=timezone,
            active=True,
            anchor_kind=anchor_kind,
            starts_at=anchor,
            template_task_id=task.id,
        )
        self.session.add(rule)
        self.session.flush()
        task.recurrence_rule_id = rule.id
        task.recurrence_occurrence_at = anchor or utc_now()
        if task.status == TaskStatus.inbox:
            task.status = TaskStatus.planned
            self.session.add(
                ActivityLog(
                    user_id=self.user_id,
                    task_id=task.id,
                    action="task_status_changed",
                    details="inbox -> planned",
                )
            )
        self.session.add(
            ActivityLog(
                user_id=self.user_id,
                task_id=task.id,
                action="recurrence_created",
                details=rrule_text or f"After completion: {completion_days} days",
            )
        )
        if rrule_text:
            generate_next(self.session, rule, force=True)
        if commit:
            self.session.commit()
            self.session.refresh(rule)
        else:
            self.session.flush()
        return rule

    def deactivate(self, rule_id: int) -> RecurrenceRule:
        rule = self.get(rule_id)
        if rule is None:
            raise LookupError("Recurrence not found")
        rule.active = False
        self.session.add(
            ActivityLog(
                user_id=self.user_id,
                task_id=rule.template_task_id,
                action="recurrence_stopped",
            )
        )
        self.session.commit()
        return rule

    def instances(self, rule_id: int) -> list[Task]:
        rule = self.get(rule_id)
        if rule is None:
            raise LookupError("Recurrence not found")
        return list(
            self.session.scalars(
                select(Task)
                .where(Task.user_id == self.user_id, Task.recurrence_rule_id == rule_id)
                .order_by(Task.recurrence_occurrence_at, Task.id)
            )
        )


def generate_next(
    session: Session,
    rule: RecurrenceRule,
    *,
    force: bool = False,
    not_before: datetime | None = None,
) -> Task | None:
    if not rule.active:
        return None
    instances = list(
        session.scalars(
            select(Task)
            .where(Task.user_id == rule.user_id, Task.recurrence_rule_id == rule.id)
            .order_by(Task.recurrence_occurrence_at, Task.id)
        )
    )
    if not instances:
        return None
    latest = instances[-1]
    if not force and latest.status != TaskStatus.completed:
        return None
    template = session.scalar(
        select(Task).where(
            Task.id == rule.template_task_id, Task.user_id == rule.user_id
        )
    )
    if template is None:
        return None
    if rule.after_completion_days is not None:
        if latest.completed_at is None:
            return None
        completed = in_zone(latest.completed_at, rule.timezone)
        next_at = to_utc(completed + timedelta(days=rule.after_completion_days))
    else:
        first_local = in_zone(rule.starts_at, rule.timezone)
        latest_local = in_zone(latest.recurrence_occurrence_at, rule.timezone)
        threshold = latest_local
        if not_before is not None:
            threshold = max(threshold, in_zone(not_before, rule.timezone))
        result = rrulestr("RRULE:" + rule.rrule, dtstart=first_local).after(threshold)
        if result is None:
            return None
        next_at = to_utc(result)
    existing = session.scalar(
        select(Task).where(
            Task.recurrence_rule_id == rule.id, Task.recurrence_occurrence_at == next_at
        )
    )
    if existing:
        return existing
    first = rule.starts_at or template.recurrence_occurrence_at
    deadline = shifted(template.deadline, first, next_at, rule.timezone)
    scheduled_start = shifted(template.scheduled_start, first, next_at, rule.timezone)
    scheduled_end = shifted(template.scheduled_end, first, next_at, rule.timezone)
    if rule.after_completion_days is not None:
        if rule.anchor_kind == "scheduled_start":
            scheduled_start = next_at
            if template.scheduled_start and template.scheduled_end:
                scheduled_end = next_at + (
                    aware(template.scheduled_end) - aware(template.scheduled_start)
                )
        else:
            deadline = next_at
    task = Task(
        user_id=rule.user_id,
        title=template.title,
        description=template.description,
        status=TaskStatus.planned,
        manual_priority=template.manual_priority,
        start_at=shifted(template.start_at, first, next_at, rule.timezone),
        scheduled_start=scheduled_start,
        scheduled_end=scheduled_end,
        deadline=deadline,
        estimated_minutes=template.estimated_minutes,
        actual_minutes=None,
        project_id=template.project_id,
        context=template.context,
        parent_task_id=template.parent_task_id,
        recurrence_rule_id=rule.id,
        recurrence_parent_task_id=latest.id,
        recurrence_occurrence_at=next_at,
        source="recurrence",
        tags=list(template.tags),
    )
    session.add(task)
    session.flush()
    for reminder in session.scalars(
        select(Reminder).where(
            Reminder.task_id == template.id,
            Reminder.relative_to.is_not(None),
            Reminder.status != ReminderStatus.cancelled,
        )
    ):
        anchor = getattr(task, reminder.relative_to, None)
        if anchor is not None:
            session.add(
                Reminder(
                    user_id=rule.user_id,
                    task_id=task.id,
                    title=reminder.title,
                    scheduled_at=aware(anchor)
                    - timedelta(minutes=reminder.offset_minutes or 0),
                    channel=reminder.channel,
                    status=ReminderStatus.pending,
                    relative_to=reminder.relative_to,
                    offset_minutes=reminder.offset_minutes,
                )
            )
    session.add(
        ActivityLog(
            user_id=rule.user_id,
            task_id=task.id,
            action="recurring_instance_created",
            details=f"Rule #{rule.id}; from task #{latest.id}; {next_at.isoformat()}",
        )
    )
    return task


def generate_after_completion(session: Session, task: Task) -> None:
    if task.recurrence_rule_id is None:
        return
    rule = session.scalar(
        select(RecurrenceRule).where(
            RecurrenceRule.id == task.recurrence_rule_id,
            RecurrenceRule.user_id == task.user_id,
            RecurrenceRule.active.is_(True),
        )
    )
    if rule is not None:
        generate_next(session, rule)


def ensure_upcoming(session: Session, *, now: datetime | None = None) -> int:
    """Keep at most one future fixed occurrence per active rule."""
    now = aware(now or utc_now())
    created = 0
    rules = session.scalars(
        select(RecurrenceRule).where(
            RecurrenceRule.active.is_(True), RecurrenceRule.rrule.is_not(None)
        )
    ).all()
    for rule in rules:
        latest = session.scalar(
            select(Task)
            .where(Task.user_id == rule.user_id, Task.recurrence_rule_id == rule.id)
            .order_by(Task.recurrence_occurrence_at.desc(), Task.id.desc())
            .limit(1)
        )
        if latest is None or aware(latest.recurrence_occurrence_at) > now:
            continue
        if generate_next(session, rule, force=True, not_before=now) is not None:
            created += 1
            session.commit()
    return created
