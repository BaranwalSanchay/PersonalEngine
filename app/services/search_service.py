"""Local full-text search plus structured task filters."""

import re
import shlex
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import String, case, cast, func, select, text
from sqlalchemy.orm import Session

from app.models import Priority, Project, Reminder, Tag, Task, TaskStatus

ACTIVE_STATUSES = (
    TaskStatus.inbox,
    TaskStatus.planned,
    TaskStatus.in_progress,
    TaskStatus.waiting,
    TaskStatus.blocked,
    TaskStatus.deferred,
)
FILTER_KEYS = {
    "project",
    "tag",
    "priority",
    "status",
    "due",
    "context",
    "scheduled",
    "source",
    "recurring",
    "reminder",
    "completed",
}
WORD_PATTERN = re.compile(r"\w+", re.UNICODE)


@dataclass(frozen=True)
class SearchFilters:
    text: str = ""
    status: str = ""
    priority: str = ""
    due: str = ""
    scheduled: str = ""
    project: str = ""
    tag: str = ""
    context: str = ""
    source: str = ""
    recurring: str = ""
    reminder: str = ""
    completed: str = ""
    sort: str = "-created_at"


def parse_query(query: str, explicit: SearchFilters | None = None) -> SearchFilters:
    filters = explicit or SearchFilters()
    free_words = []
    try:
        parts = shlex.split(query)
    except ValueError as error:
        raise ValueError("Search quotes are not balanced") from error
    for part in parts:
        key, separator, value = part.partition(":")
        if separator and key.lower() in FILTER_KEYS:
            if not value:
                raise ValueError(f"{key} needs a value")
            filters = replace(filters, **{key.lower(): value})
        else:
            free_words.append(part)
    return replace(filters, text=" ".join(free_words))


class SQLiteFTSAdapter:
    @staticmethod
    def predicate(query: str):
        words = WORD_PATTERN.findall(query)[:20]
        if not words:
            return None
        expression = " AND ".join(f'"{word[:100]}"' for word in words)
        return text(
            "tasks.id IN (SELECT rowid FROM task_search "
            "WHERE task_search MATCH :fts_query)"
        ).bindparams(fts_query=expression)


class PostgreSQLFTSAdapter:
    @staticmethod
    def predicate(query: str):
        project_name = (
            select(Project.name)
            .where(Project.id == Task.project_id)
            .correlate(Task)
            .scalar_subquery()
        )
        tag_names = (
            select(func.string_agg(Tag.name, " "))
            .select_from(
                Tag.__table__.join(
                    Task.tags.property.secondary,
                    Tag.id == Task.tags.property.secondary.c.tag_id,
                )
            )
            .where(Task.tags.property.secondary.c.task_id == Task.id)
            .correlate(Task)
            .scalar_subquery()
        )
        vector = func.to_tsvector(
            "simple",
            func.concat_ws(
                " ",
                Task.title,
                Task.description,
                Task.context,
                project_name,
                tag_names,
            ),
        )
        return vector.op("@@")(func.websearch_to_tsquery("simple", query))


class SearchService:
    def __init__(self, session: Session, user_id: int, timezone: str) -> None:
        self.session = session
        self.user_id = user_id
        self.zone = ZoneInfo(timezone)

    def tasks(self, filters: SearchFilters, now: datetime | None = None) -> list[Task]:
        now = now or datetime.now(UTC)
        statement = select(Task).where(Task.user_id == self.user_id)
        if filters.text.strip():
            adapter = (
                SQLiteFTSAdapter
                if self.session.bind.dialect.name == "sqlite"
                else PostgreSQLFTSAdapter
            )
            predicate = adapter.predicate(filters.text)
            if predicate is not None:
                statement = statement.where(predicate)
        if filters.status:
            if filters.status in ("open", "active"):
                statement = statement.where(Task.status.in_(ACTIVE_STATUSES))
            else:
                statement = statement.where(Task.status == TaskStatus(filters.status))
        if filters.priority:
            statement = statement.where(
                Task.manual_priority == Priority(filters.priority)
            )
        if filters.project:
            statement = statement.where(
                Task.project.has(
                    (Project.name.ilike(f"%{filters.project}%"))
                    | (cast(Project.id, String) == filters.project)
                )
            )
        if filters.tag:
            statement = statement.where(Task.tags.any(Tag.name.ilike(filters.tag)))
        if filters.context:
            statement = statement.where(Task.context.ilike(filters.context))
        if filters.source:
            statement = statement.where(Task.source == filters.source)
        if filters.recurring:
            statement = statement.where(
                Task.recurrence_rule_id.is_not(None)
                if self._boolean(filters.recurring)
                else Task.recurrence_rule_id.is_(None)
            )
        if filters.reminder:
            has_reminder = (
                select(Reminder.id).where(Reminder.task_id == Task.id).exists()
            )
            statement = statement.where(
                has_reminder if self._boolean(filters.reminder) else ~has_reminder
            )
        statement = self._date_filter(statement, Task.deadline, filters.due, now)
        statement = self._date_filter(
            statement, Task.scheduled_start, filters.scheduled, now
        )
        statement = self._date_filter(
            statement, Task.completed_at, filters.completed, now
        )
        order = self._sort(filters.sort)
        return list(self.session.scalars(statement.order_by(*order)))

    @staticmethod
    def _boolean(value: str) -> bool:
        if value.lower() in ("yes", "true", "1"):
            return True
        if value.lower() in ("no", "false", "0"):
            return False
        raise ValueError("Use yes or no for recurring/reminder filters")

    def _date_filter(self, statement, column, value: str, now: datetime):
        if not value:
            return statement
        value = value.lower()
        today = now.astimezone(self.zone).date()
        if value == "overdue":
            return statement.where(column < now)
        if value.startswith("<") and value.endswith("d"):
            try:
                days = int(value[1:-1])
            except ValueError as error:
                raise ValueError("Use a date or a range such as <7d") from error
            if not 1 <= days <= 3650:
                raise ValueError("Day range must be between 1 and 3650")
            return statement.where(column >= now, column < now + timedelta(days=days))
        if value == "today":
            day = today
        elif value == "tomorrow":
            day = today + timedelta(days=1)
        elif value == "week":
            start = datetime.combine(today, time.min, self.zone).astimezone(UTC)
            end = datetime.combine(
                today + timedelta(days=7), time.min, self.zone
            ).astimezone(UTC)
            return statement.where(column >= start, column < end)
        else:
            try:
                day = date.fromisoformat(value)
            except ValueError as error:
                raise ValueError(
                    "Use today, tomorrow, week, overdue, <7d, or YYYY-MM-DD"
                ) from error
        start = datetime.combine(day, time.min, self.zone).astimezone(UTC)
        end = datetime.combine(day + timedelta(days=1), time.min, self.zone).astimezone(
            UTC
        )
        return statement.where(column >= start, column < end)

    @staticmethod
    def _sort(value: str):
        descending = value.startswith("-")
        name = value[1:] if descending else value
        priority = case(
            (Task.manual_priority == Priority.critical, 0),
            (Task.manual_priority == Priority.high, 1),
            (Task.manual_priority == Priority.medium, 2),
            (Task.manual_priority == Priority.low, 3),
            else_=4,
        )
        columns = {
            "title": Task.title,
            "status": Task.status,
            "priority": priority,
            "deadline": Task.deadline,
            "scheduled": Task.scheduled_start,
            "created_at": Task.created_at,
        }
        if name not in columns:
            raise ValueError("Unknown sort column")
        column = columns[name]
        ordered = column.desc() if descending else column.asc()
        if name in ("deadline", "scheduled"):
            return (case((column.is_(None), 1), else_=0), ordered, Task.id.asc())
        return (ordered, Task.id.asc())
