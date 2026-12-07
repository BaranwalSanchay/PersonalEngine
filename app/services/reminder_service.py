"""Reminder lifecycle, relative timing, and durable due processing."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from sqlalchemy import and_, or_, select, update
from sqlalchemy.orm import Session

from app.db import utc_now
from app.models import (
    ActivityLog,
    Event,
    Reminder,
    ReminderDelivery,
    ReminderStatus,
    Task,
    TaskStatus,
)

MAX_DELIVERY_ATTEMPTS = 3
CLAIM_LEASE = timedelta(minutes=5)
ACTIVE_STATUSES = (ReminderStatus.pending, ReminderStatus.snoozed)


def utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def due_condition(now: datetime):
    """SQL predicate shared by the scan and conditional claim."""
    return or_(
        and_(
            Reminder.status == ReminderStatus.pending,
            Reminder.scheduled_at <= now,
            or_(Reminder.next_attempt_at.is_(None), Reminder.next_attempt_at <= now),
        ),
        and_(
            Reminder.status == ReminderStatus.snoozed,
            Reminder.snoozed_until <= now,
        ),
        and_(
            Reminder.status == ReminderStatus.due,
            Reminder.claimed_at <= now - CLAIM_LEASE,
        ),
    )


class ReminderService:
    def __init__(self, session: Session, user_id: int):
        self.session = session
        self.user_id = user_id

    def get(self, reminder_id: int) -> Reminder | None:
        return self.session.scalar(
            select(Reminder).where(
                Reminder.id == reminder_id, Reminder.user_id == self.user_id
            )
        )

    def list(self) -> list[Reminder]:
        return list(
            self.session.scalars(
                select(Reminder)
                .where(Reminder.user_id == self.user_id)
                .order_by(Reminder.scheduled_at, Reminder.id)
            )
        )

    def create(
        self,
        *,
        title: str,
        task_id: int | None = None,
        event_id: int | None = None,
        scheduled_at: datetime | None = None,
        relative_to: str | None = None,
        offset_minutes: int | None = None,
        channel: str = "in_app",
        commit: bool = True,
    ) -> Reminder:
        title = self._title(title)
        target = self._target(task_id, event_id)
        when = self._time(target, scheduled_at, relative_to, offset_minutes)
        if channel not in ("in_app", "browser", "telegram"):
            raise ValueError("Choose in-app, browser, or Telegram channel")
        reminder = Reminder(
            user_id=self.user_id,
            task_id=task_id,
            event_id=event_id,
            title=title,
            scheduled_at=when,
            channel=channel,
            relative_to=relative_to,
            offset_minutes=offset_minutes,
            status=ReminderStatus.pending,
        )
        self.session.add(reminder)
        self.session.flush()
        self._log(reminder, "reminder_created", when.isoformat())
        if commit:
            self.session.commit()
            self.session.refresh(reminder)
        else:
            self.session.flush()
        return reminder

    def update(
        self,
        reminder_id: int,
        *,
        title: str,
        scheduled_at: datetime | None,
        relative_to: str | None,
        offset_minutes: int | None,
        channel: str,
    ) -> Reminder:
        reminder = self._require(reminder_id)
        if reminder.status in (ReminderStatus.acknowledged, ReminderStatus.cancelled):
            raise ValueError("This reminder is closed")
        target = self._target(reminder.task_id, reminder.event_id)
        when = self._time(target, scheduled_at, relative_to, offset_minutes)
        if channel not in ("in_app", "browser", "telegram"):
            raise ValueError("Choose in-app, browser, or Telegram channel")
        old = reminder.scheduled_at
        reminder.title = self._title(title)
        reminder.scheduled_at = when
        reminder.relative_to = relative_to
        reminder.offset_minutes = offset_minutes
        reminder.channel = channel
        reminder.status = ReminderStatus.pending
        reminder.snoozed_until = None
        reminder.next_attempt_at = None
        reminder.claimed_at = None
        reminder.retry_count = 0
        reminder.last_error = None
        reminder.sent_at = None
        reminder.acknowledged_at = None
        self._log(reminder, "reminder_updated", f"{old} -> {when}")
        self.session.commit()
        return reminder

    def snooze(self, reminder_id: int, until: datetime) -> Reminder:
        reminder = self._require(reminder_id)
        if reminder.status in (ReminderStatus.acknowledged, ReminderStatus.cancelled):
            raise ValueError("This reminder is closed")
        until = utc(until)
        if until <= utc_now():
            raise ValueError("Snooze time must be in the future")
        reminder.status = ReminderStatus.snoozed
        reminder.snoozed_until = until
        reminder.claimed_at = None
        reminder.next_attempt_at = None
        reminder.retry_count = 0
        self._log(reminder, "reminder_snoozed", until.isoformat())
        self.session.commit()
        return reminder

    def acknowledge(self, reminder_id: int) -> Reminder:
        reminder = self._require(reminder_id)
        if reminder.status != ReminderStatus.sent:
            raise ValueError("Only delivered reminders can be acknowledged")
        reminder.status = ReminderStatus.acknowledged
        reminder.acknowledged_at = utc_now()
        self._log(reminder, "reminder_acknowledged")
        self.session.commit()
        return reminder

    def complete(self, reminder_id: int) -> Reminder:
        reminder = self._require(reminder_id)
        if reminder.status in (ReminderStatus.acknowledged, ReminderStatus.cancelled):
            raise ValueError("This reminder is already closed")
        reminder.status = ReminderStatus.acknowledged
        reminder.acknowledged_at = utc_now()
        reminder.claimed_at = None
        self._log(reminder, "reminder_completed")
        self.session.commit()
        return reminder

    def cancel(self, reminder_id: int) -> Reminder:
        reminder = self._require(reminder_id)
        if reminder.status == ReminderStatus.acknowledged:
            raise ValueError("Acknowledged reminders are already closed")
        reminder.status = ReminderStatus.cancelled
        reminder.claimed_at = None
        self._log(reminder, "reminder_cancelled")
        self.session.commit()
        return reminder

    def _require(self, reminder_id: int) -> Reminder:
        reminder = self.get(reminder_id)
        if reminder is None:
            raise LookupError("Reminder not found")
        return reminder

    def _target(self, task_id: int | None, event_id: int | None) -> Task | Event:
        if (task_id is None) == (event_id is None):
            raise ValueError("Choose exactly one task or event")
        if task_id is not None:
            target = self.session.scalar(
                select(Task).where(Task.id == task_id, Task.user_id == self.user_id)
            )
        else:
            target = self.session.scalar(
                select(Event).where(Event.id == event_id, Event.user_id == self.user_id)
            )
        if target is None:
            raise ValueError("Target does not belong to this user")
        return target

    @staticmethod
    def _time(
        target: Task | Event,
        scheduled_at: datetime | None,
        relative_to: str | None,
        offset_minutes: int | None,
    ) -> datetime:
        if relative_to:
            allowed = (
                ("deadline", "scheduled_start")
                if isinstance(target, Task)
                else ("start_at",)
            )
            if relative_to not in allowed:
                raise ValueError("Choose a valid relative anchor")
            if offset_minutes is None or not 0 <= offset_minutes <= 525600:
                raise ValueError("Minutes before must be between 0 and 525600")
            anchor = getattr(target, relative_to)
            if anchor is None:
                raise ValueError("The relative anchor has no date")
            return utc(anchor) - timedelta(minutes=offset_minutes)
        if offset_minutes is not None:
            raise ValueError("Minutes before requires a relative anchor")
        if scheduled_at is None:
            raise ValueError("Choose a reminder time")
        return utc(scheduled_at)

    @staticmethod
    def _title(value: str) -> str:
        title = value.strip()
        if not title or len(title) > 500:
            raise ValueError("Reminder title must be 1 to 500 characters")
        return title

    def _log(self, reminder: Reminder, action: str, details: str | None = None) -> None:
        self.session.add(
            ActivityLog(
                user_id=self.user_id,
                task_id=reminder.task_id,
                event_id=reminder.event_id,
                action=action,
                details=f"Reminder #{reminder.id}: {details}"
                if details
                else f"Reminder #{reminder.id}",
            )
        )


def sync_task_relative_reminders(session: Session, task: Task) -> None:
    reminders = session.scalars(
        select(Reminder).where(
            Reminder.task_id == task.id,
            Reminder.user_id == task.user_id,
            Reminder.relative_to.is_not(None),
            Reminder.status.in_(ACTIVE_STATUSES),
        )
    )
    for reminder in reminders:
        anchor = getattr(task, reminder.relative_to, None)
        if anchor is None:
            reminder.status = ReminderStatus.cancelled
            action, details = "reminder_cancelled", "Relative anchor removed"
        else:
            when = utc(anchor) - timedelta(minutes=reminder.offset_minutes or 0)
            if utc(reminder.scheduled_at) == when:
                continue
            details = f"{reminder.scheduled_at} -> {when}"
            reminder.scheduled_at = when
            reminder.status = ReminderStatus.pending
            reminder.snoozed_until = None
            reminder.next_attempt_at = None
            action = "reminder_rescheduled"
        session.add(
            ActivityLog(
                user_id=task.user_id,
                task_id=task.id,
                action=action,
                details=f"Reminder #{reminder.id}: {details}",
            )
        )


def claim_next(session: Session, now: datetime) -> Reminder | None:
    """Atomically claim one eligible reminder for this worker."""
    now = utc(now)
    candidates = session.scalars(
        select(Reminder.id)
        .where(due_condition(now))
        .order_by(Reminder.scheduled_at, Reminder.id)
        .limit(20)
    ).all()
    for reminder_id in candidates:
        result = session.execute(
            update(Reminder)
            .where(Reminder.id == reminder_id, due_condition(now))
            .values(status=ReminderStatus.due, claimed_at=now)
            .execution_options(synchronize_session=False)
        )
        session.commit()
        if result.rowcount == 1:
            return session.get(Reminder, reminder_id)
    return None


def sync_event_reminders(session: Session) -> None:
    """Follow event edits/imports before claiming alerts at their old times."""
    reminders = session.scalars(
        select(Reminder).where(
            Reminder.event_id.is_not(None), Reminder.status.in_(ACTIVE_STATUSES)
        )
    )
    for reminder in reminders:
        event = session.get(Event, reminder.event_id)
        if event is None or event.sync_status == "deleted":
            reminder.status = ReminderStatus.cancelled
        elif reminder.relative_to == "start_at":
            when = utc(event.start_at) - timedelta(minutes=reminder.offset_minutes or 0)
            if utc(reminder.scheduled_at) != when:
                reminder.scheduled_at = when
                reminder.snoozed_until = None
                reminder.next_attempt_at = None
                reminder.retry_count = 0
                reminder.last_error = None
                reminder.status = ReminderStatus.pending
    session.commit()


def process_due(
    session: Session,
    *,
    now: datetime | None = None,
    notifier: Callable[[Reminder], None] | None = None,
    limit: int = 100,
    escalate_on_failure: bool = False,
) -> int:
    """Claim, deliver, and record outcomes in bounded batches."""
    now = utc(now or utc_now())
    sync_event_reminders(session)
    processed = 0
    for _ in range(limit):
        reminder = claim_next(session, now)
        if reminder is None:
            break
        target = (
            session.get(Task, reminder.task_id)
            if reminder.task_id
            else session.get(Event, reminder.event_id)
        )
        if (
            target is None
            or isinstance(target, Task)
            and target.status in (TaskStatus.completed, TaskStatus.cancelled)
            or isinstance(target, Event)
            and target.sync_status == "deleted"
        ):
            reminder.status = ReminderStatus.cancelled
            reminder.claimed_at = None
            session.commit()
            continue
        try:
            if notifier is not None:
                notifier(reminder)
        except Exception as error:
            reminder.retry_count += 1
            reminder.last_error = str(error)[:1000]
            if reminder.retry_count >= MAX_DELIVERY_ATTEMPTS:
                reminder.status = ReminderStatus.failed
                if escalate_on_failure:
                    reminder.escalation_level += 1
            else:
                reminder.status = ReminderStatus.pending
                reminder.next_attempt_at = now + timedelta(
                    minutes=2 ** (reminder.retry_count - 1)
                )
            outcome = "failed"
            details = reminder.last_error
        else:
            reminder.status = ReminderStatus.sent
            reminder.sent_at = now
            reminder.next_attempt_at = None
            reminder.last_error = None
            outcome = "sent"
            details = None
        reminder.claimed_at = None
        session.add(
            ReminderDelivery(
                user_id=reminder.user_id,
                reminder_id=reminder.id,
                channel=reminder.channel,
                outcome=outcome,
                error=details,
                attempted_at=now,
            )
        )
        session.add(
            ActivityLog(
                user_id=reminder.user_id,
                task_id=reminder.task_id,
                event_id=reminder.event_id,
                action=f"reminder_{outcome}",
                details=f"Reminder #{reminder.id}"
                + (f": {details}" if details else ""),
            )
        )
        session.commit()
        processed += 1
    return processed
