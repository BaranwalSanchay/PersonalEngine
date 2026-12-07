"""Domain models and database constraints."""

from datetime import date, datetime, time
from enum import StrEnum

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    String,
    Table,
    Text,
    Time,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, foreign, mapped_column, relationship

from app.db import Base, utc_now


class TaskStatus(StrEnum):
    inbox = "inbox"
    planned = "planned"
    in_progress = "in_progress"
    waiting = "waiting"
    blocked = "blocked"
    deferred = "deferred"
    completed = "completed"
    cancelled = "cancelled"


class Priority(StrEnum):
    critical = "critical"
    high = "high"
    medium = "medium"
    low = "low"
    someday = "someday"


class ReminderStatus(StrEnum):
    pending = "pending"
    due = "due"
    sent = "sent"
    snoozed = "snoozed"
    acknowledged = "acknowledged"
    cancelled = "cancelled"
    failed = "failed"


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now
    )


class User(TimestampMixin, Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str | None] = mapped_column(String(255), unique=True)
    username: Mapped[str] = mapped_column(String(100), unique=True)
    display_name: Mapped[str] = mapped_column(String(255))
    timezone: Mapped[str] = mapped_column(String(100), default="Asia/Kolkata")
    locale: Mapped[str] = mapped_column(String(20), default="en")
    working_hours_start: Mapped[time | None] = mapped_column(Time)
    working_hours_end: Mapped[time | None] = mapped_column(Time)


class ThoughtPage(TimestampMixin, Base):
    __tablename__ = "thought_pages"
    __table_args__ = (UniqueConstraint("user_id", "entry_date"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    entry_date: Mapped[date] = mapped_column(Date, index=True)
    body: Mapped[str] = mapped_column(Text, default="")


class Project(TimestampMixin, Base):
    __tablename__ = "projects"
    __table_args__ = (UniqueConstraint("user_id", "name"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    name: Mapped[str] = mapped_column(String(255))
    description: Mapped[str] = mapped_column(Text, default="")
    notes: Mapped[str] = mapped_column(Text, default="", server_default="")
    status: Mapped[str] = mapped_column(String(30), default="active")
    accent_color: Mapped[str | None] = mapped_column(String(20))
    start_date: Mapped[date | None] = mapped_column(Date)
    target_date: Mapped[date | None] = mapped_column(Date)
    archived: Mapped[bool] = mapped_column(Boolean, default=False)
    tasks: Mapped[list["Task"]] = relationship(back_populates="project")
    events: Mapped[list["Event"]] = relationship(
        back_populates="project",
        primaryjoin=lambda: Project.id == foreign(Event.project_id),
    )


task_tags = Table(
    "task_tags",
    Base.metadata,
    Column("task_id", ForeignKey("tasks.id", ondelete="CASCADE"), primary_key=True),
    Column("tag_id", ForeignKey("tags.id", ondelete="CASCADE"), primary_key=True),
)


class Tag(TimestampMixin, Base):
    __tablename__ = "tags"
    __table_args__ = (UniqueConstraint("user_id", "name"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    name: Mapped[str] = mapped_column(String(100))
    accent_color: Mapped[str | None] = mapped_column(String(20))
    tasks: Mapped[list["Task"]] = relationship(
        secondary=task_tags, back_populates="tags"
    )


class TaskList(TimestampMixin, Base):
    __tablename__ = "task_lists"
    __table_args__ = (UniqueConstraint("user_id", "name"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    name: Mapped[str] = mapped_column(String(255))
    accent_color: Mapped[str] = mapped_column(String(20), default="#455bd1")
    pinned: Mapped[bool] = mapped_column(Boolean, default=False)
    tasks: Mapped[list["Task"]] = relationship(
        back_populates="task_list",
        primaryjoin=lambda: TaskList.id == foreign(Task.task_list_id),
    )


class RecurrenceRule(TimestampMixin, Base):
    __tablename__ = "recurrence_rules"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    rrule: Mapped[str | None] = mapped_column(Text)
    after_completion_days: Mapped[int | None] = mapped_column(Integer)
    timezone: Mapped[str] = mapped_column(String(100), default="Asia/Kolkata")
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    template_task_id: Mapped[int | None] = mapped_column(Integer)
    anchor_kind: Mapped[str | None] = mapped_column(String(30))
    starts_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (
        CheckConstraint(
            "(rrule IS NOT NULL AND after_completion_days IS NULL) OR "
            "(rrule IS NULL AND after_completion_days IS NOT NULL)",
            name="recurrence_kind",
        ),
        CheckConstraint(
            "after_completion_days IS NULL OR after_completion_days > 0",
            name="positive_completion_days",
        ),
    )


class Task(TimestampMixin, Base):
    __tablename__ = "tasks"
    __table_args__ = (
        CheckConstraint(
            "estimated_minutes IS NULL OR estimated_minutes >= 0",
            name="estimate_nonnegative",
        ),
        CheckConstraint(
            "actual_minutes IS NULL OR actual_minutes >= 0", name="actual_nonnegative"
        ),
        CheckConstraint(
            "scheduled_end IS NULL OR scheduled_start IS NULL OR "
            "scheduled_end > scheduled_start",
            name="scheduled_order",
        ),
        Index(
            "uq_tasks_recurrence_occurrence",
            "recurrence_rule_id",
            "recurrence_occurrence_at",
            unique=True,
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    title: Mapped[str] = mapped_column(String(500))
    description: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[TaskStatus] = mapped_column(
        Enum(TaskStatus, native_enum=False, create_constraint=True),
        default=TaskStatus.inbox,
    )
    manual_priority: Mapped[Priority] = mapped_column(
        Enum(Priority, native_enum=False, create_constraint=True),
        default=Priority.medium,
    )
    computed_priority_score: Mapped[float | None]
    start_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    scheduled_start: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    scheduled_end: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deadline: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    estimated_minutes: Mapped[int | None]
    actual_minutes: Mapped[int | None]
    project_id: Mapped[int | None] = mapped_column(
        ForeignKey("projects.id"), index=True
    )
    task_list_id: Mapped[int | None] = mapped_column(Integer, index=True)
    pinned: Mapped[bool] = mapped_column(Boolean, default=False)
    accent_color: Mapped[str | None] = mapped_column(String(20))
    context: Mapped[str | None] = mapped_column(String(100))
    parent_task_id: Mapped[int | None] = mapped_column(ForeignKey("tasks.id"))
    recurrence_rule_id: Mapped[int | None] = mapped_column(
        ForeignKey("recurrence_rules.id")
    )
    recurrence_parent_task_id: Mapped[int | None] = mapped_column(Integer)
    recurrence_occurrence_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )
    source: Mapped[str] = mapped_column(String(50), default="web")
    source_reference: Mapped[str | None] = mapped_column(String(255))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    project: Mapped[Project | None] = relationship(back_populates="tasks")
    task_list: Mapped[TaskList | None] = relationship(
        back_populates="tasks",
        primaryjoin=lambda: TaskList.id == foreign(Task.task_list_id),
    )
    tags: Mapped[list[Tag]] = relationship(secondary=task_tags, back_populates="tasks")
    reminders: Mapped[list["Reminder"]] = relationship(back_populates="task")


class Event(TimestampMixin, Base):
    __tablename__ = "events"
    __table_args__ = (
        CheckConstraint("end_at > start_at", name="event_order"),
        UniqueConstraint("user_id", "external_provider", "external_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    title: Mapped[str] = mapped_column(String(500))
    description: Mapped[str] = mapped_column(Text, default="")
    start_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    end_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    all_day: Mapped[bool] = mapped_column(Boolean, default=False)
    location: Mapped[str | None] = mapped_column(String(500))
    calendar_name: Mapped[str | None] = mapped_column(String(255))
    external_provider: Mapped[str | None] = mapped_column(String(50))
    external_id: Mapped[str | None] = mapped_column(String(255))
    external_calendar_id: Mapped[str | None] = mapped_column(String(255))
    sync_status: Mapped[str | None] = mapped_column(String(30))
    accent_color: Mapped[str | None] = mapped_column(String(20))
    project_id: Mapped[int | None] = mapped_column(Integer, index=True)
    project: Mapped[Project | None] = relationship(
        back_populates="events",
        primaryjoin=lambda: Project.id == foreign(Event.project_id),
    )


class Reminder(TimestampMixin, Base):
    __tablename__ = "reminders"
    __table_args__ = (
        CheckConstraint(
            "(task_id IS NOT NULL) != (event_id IS NOT NULL)", name="one_target"
        ),
        CheckConstraint("escalation_level >= 0", name="escalation_nonnegative"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    task_id: Mapped[int | None] = mapped_column(ForeignKey("tasks.id"), index=True)
    event_id: Mapped[int | None] = mapped_column(ForeignKey("events.id"), index=True)
    title: Mapped[str] = mapped_column(String(500))
    scheduled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    channel: Mapped[str] = mapped_column(String(30), default="in_app")
    status: Mapped[ReminderStatus] = mapped_column(
        Enum(ReminderStatus, native_enum=False, create_constraint=True),
        default=ReminderStatus.pending,
    )
    snoozed_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    escalation_level: Mapped[int] = mapped_column(Integer, default=0)
    recurrence_rule_id: Mapped[int | None] = mapped_column(
        ForeignKey("recurrence_rules.id")
    )
    relative_to: Mapped[str | None] = mapped_column(String(30))
    offset_minutes: Mapped[int | None] = mapped_column(Integer)
    retry_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    next_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(Text)
    task: Mapped[Task | None] = relationship(back_populates="reminders")


class ReminderDelivery(Base):
    __tablename__ = "reminder_deliveries"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    reminder_id: Mapped[int] = mapped_column(ForeignKey("reminders.id"), index=True)
    channel: Mapped[str] = mapped_column(String(30))
    outcome: Mapped[str] = mapped_column(String(30))
    error: Mapped[str | None] = mapped_column(Text)
    attempted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now
    )


class ActivityLog(Base):
    __tablename__ = "activity_logs"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    task_id: Mapped[int | None] = mapped_column(ForeignKey("tasks.id"), index=True)
    event_id: Mapped[int | None] = mapped_column(ForeignKey("events.id"), index=True)
    action: Mapped[str] = mapped_column(String(100))
    details: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now
    )


class IntegrationAccount(TimestampMixin, Base):
    __tablename__ = "integration_accounts"
    __table_args__ = (UniqueConstraint("user_id", "provider", "external_user_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    provider: Mapped[str] = mapped_column(String(50))
    external_user_id: Mapped[str] = mapped_column(String(255))
    display_name: Mapped[str | None] = mapped_column(String(255))
    encrypted_token: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(30), default="disconnected")
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class GoogleCalendar(TimestampMixin, Base):
    __tablename__ = "google_calendars"
    __table_args__ = (UniqueConstraint("account_id", "external_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    account_id: Mapped[int] = mapped_column(
        ForeignKey("integration_accounts.id"), index=True
    )
    external_id: Mapped[str] = mapped_column(String(255))
    name: Mapped[str] = mapped_column(String(255))
    selected: Mapped[bool] = mapped_column(Boolean, default=False)
    sync_token: Mapped[str | None] = mapped_column(Text)
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(Text)


class GoogleReminderExport(TimestampMixin, Base):
    __tablename__ = "google_reminder_exports"

    reminder_id: Mapped[int] = mapped_column(
        ForeignKey("reminders.id"), primary_key=True
    )
    account_id: Mapped[int] = mapped_column(ForeignKey("integration_accounts.id"))
    calendar_id: Mapped[str] = mapped_column(String(255))
    event_id: Mapped[str] = mapped_column(String(255))
    payload_hash: Mapped[str] = mapped_column(String(64))


class OutlookCalendar(TimestampMixin, Base):
    __tablename__ = "outlook_calendars"
    __table_args__ = (UniqueConstraint("account_id", "external_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    account_id: Mapped[int] = mapped_column(
        ForeignKey("integration_accounts.id"), index=True
    )
    external_id: Mapped[str] = mapped_column(String(255))
    name: Mapped[str] = mapped_column(String(255))
    is_default: Mapped[bool] = mapped_column(Boolean, default=False)
    selected: Mapped[bool] = mapped_column(Boolean, default=False)
    delta_link: Mapped[str | None] = mapped_column(Text)
    window_start: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    window_end: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(Text)


class CaptureRecord(Base):
    __tablename__ = "capture_records"
    __table_args__ = (
        UniqueConstraint(
            "user_id",
            "client_request_id",
            name="uq_capture_records_user_id_client_request_id",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    undo_token: Mapped[str] = mapped_column(String(100), unique=True)
    client_request_id: Mapped[str | None] = mapped_column(String(36))
    request_fingerprint: Mapped[str | None] = mapped_column(String(64))
    source: Mapped[str] = mapped_column(String(50))
    raw_text: Mapped[str] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(String(30))
    item_id: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now
    )
    undone_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
