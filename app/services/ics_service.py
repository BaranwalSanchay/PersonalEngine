"""Import and export iCalendar events without external services."""

import re
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from dateutil.tz import resolve_imaginary
from icalendar import Calendar, Todo
from icalendar import Event as IcsEvent
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import utc_now
from app.models import ActivityLog, Event, Task, TaskStatus


@dataclass
class ImportResult:
    created: int = 0
    updated: int = 0
    unchanged: int = 0
    skipped: int = 0
    warnings: list[str] | None = None

    def __post_init__(self) -> None:
        if self.warnings is None:
            self.warnings = []


def utc_value(value: date | datetime, timezone: str) -> datetime:
    if isinstance(value, datetime):
        aware = value if value.tzinfo else value.replace(tzinfo=ZoneInfo(timezone))
    else:
        aware = datetime.combine(value, time.min, ZoneInfo(timezone))
    return resolve_imaginary(aware).astimezone(UTC)


def same_fields(event: Event, fields: dict) -> bool:
    for key, value in fields.items():
        old = getattr(event, key)
        if isinstance(value, datetime) and old is not None:
            old = old.replace(tzinfo=UTC) if old.tzinfo is None else old.astimezone(UTC)
        if old != value:
            return False
    return True


def parsed_event(component, timezone: str, calendar_name: str) -> dict:
    raw_start = component.decoded("DTSTART")
    all_day = isinstance(raw_start, date) and not isinstance(raw_start, datetime)
    if component.get("DTEND") is not None:
        raw_end = component.decoded("DTEND")
    elif component.get("DURATION") is not None:
        raw_end = raw_start + component.decoded("DURATION")
    else:
        raw_end = raw_start + (timedelta(days=1) if all_day else timedelta(hours=1))
    if all_day != (isinstance(raw_end, date) and not isinstance(raw_end, datetime)):
        raise ValueError("Start and end must both be dates or date-times")
    start, end = utc_value(raw_start, timezone), utc_value(raw_end, timezone)
    if end <= start:
        raise ValueError("End must be after start")
    title = str(component.get("SUMMARY", "Untitled event")).strip() or "Untitled event"
    location = str(component.get("LOCATION", "")).strip() or None
    if len(title) > 500 or (location and len(location) > 500):
        raise ValueError("Title or location is too long")
    source_name = str(component.get("X-PM-CALENDAR-NAME", calendar_name)).strip()
    return {
        "title": title,
        "description": str(component.get("DESCRIPTION", "")),
        "start_at": start,
        "end_at": end,
        "all_day": all_day,
        "location": location,
        "calendar_name": source_name[:255],
        "sync_status": "imported",
    }


def import_calendar(
    session: Session, user_id: int, payload: bytes, timezone: str, filename: str
) -> ImportResult:
    try:
        calendar = Calendar.from_ical(payload)
    except (ValueError, TypeError, UnicodeError) as error:
        raise ValueError("File is not a valid iCalendar document") from error
    if calendar.name != "VCALENDAR":
        raise ValueError("File is not an iCalendar document")
    name = str(calendar.get("X-WR-CALNAME", "")).strip()
    calendar_name = (name or Path(filename).stem or "Imported calendar")[:255]
    result = ImportResult()
    seen: set[str] = set()
    for component in calendar.walk("VEVENT"):
        uid = str(component.get("UID", "")).strip()
        if not uid or len(uid) > 255:
            result.skipped += 1
            result.warnings.append("Skipped an event without a valid UID")
            continue
        if component.get("RRULE") is not None:
            result.skipped += 1
            result.warnings.append(
                f"Skipped recurring series {uid}; expansion is not supported"
            )
            continue
        if component.get("RECURRENCE-ID") is not None:
            occurrence = component.decoded("RECURRENCE-ID")
            uid = f"{uid}#{occurrence.isoformat()}"
            if len(uid) > 255:
                result.skipped += 1
                result.warnings.append("Skipped an occurrence with a long UID")
                continue
        if uid in seen:
            result.skipped += 1
            result.warnings.append(f"Skipped duplicate UID in file: {uid}")
            continue
        seen.add(uid)
        try:
            fields = parsed_event(component, timezone, calendar_name)
        except (ValueError, KeyError, TypeError, OverflowError) as error:
            result.skipped += 1
            result.warnings.append(f"Skipped {uid}: {error}")
            continue
        own = re.fullmatch(r"event-(\d+)@engine\.local", uid)
        if own:
            local = session.get(Event, int(own.group(1)))
            if local is not None and local.user_id == user_id:
                result.unchanged += 1
                continue
        event = session.scalar(
            select(Event).where(
                Event.user_id == user_id,
                Event.external_provider == "ics",
                Event.external_id == uid,
            )
        )
        if event is None:
            event = Event(
                user_id=user_id,
                external_provider="ics",
                external_id=uid,
                **fields,
            )
            session.add(event)
            session.flush()
            session.add(
                ActivityLog(
                    user_id=user_id,
                    event_id=event.id,
                    action="ics_event_imported",
                    details=uid,
                )
            )
            result.created += 1
        elif not same_fields(event, fields):
            for key, value in fields.items():
                setattr(event, key, value)
            session.add(
                ActivityLog(
                    user_id=user_id,
                    event_id=event.id,
                    action="ics_event_updated",
                    details=uid,
                )
            )
            result.updated += 1
        else:
            result.unchanged += 1
    session.commit()
    return result


def export_calendar(
    session: Session, user_id: int, timezone: str, include_tasks: bool = False
) -> bytes:
    calendar = Calendar()
    calendar.add("prodid", "-//Engine//Local Calendar//EN")
    calendar.add("version", "2.0")
    calendar.add("X-WR-CALNAME", "Engine")
    zone = ZoneInfo(timezone)
    events = session.scalars(
        select(Event)
        .where(
            Event.user_id == user_id,
            (Event.sync_status.is_(None)) | (Event.sync_status != "deleted"),
        )
        .order_by(Event.id)
    )
    for item in events:
        component = IcsEvent()
        uid = item.external_id if item.external_provider == "ics" else None
        component.add("uid", uid or f"event-{item.id}@engine.local")
        component.add("summary", item.title)
        component.add("description", item.description or "")
        if item.location:
            component.add("location", item.location)
        if item.calendar_name:
            component.add("X-PM-CALENDAR-NAME", item.calendar_name)
        if item.all_day:
            component.add(
                "dtstart", item.start_at.replace(tzinfo=UTC).astimezone(zone).date()
            )
            component.add(
                "dtend", item.end_at.replace(tzinfo=UTC).astimezone(zone).date()
            )
        else:
            component.add("dtstart", item.start_at.replace(tzinfo=UTC))
            component.add("dtend", item.end_at.replace(tzinfo=UTC))
        component.add("dtstamp", utc_now())
        calendar.add_component(component)
    if include_tasks:
        tasks = session.scalars(
            select(Task).where(Task.user_id == user_id).order_by(Task.id)
        )
        for task in tasks:
            if task.status == TaskStatus.cancelled:
                continue
            todo = Todo()
            todo.add("uid", f"task-{task.id}@engine.local")
            todo.add("summary", task.title)
            todo.add("description", task.description or "")
            todo.add("dtstamp", utc_now())
            todo.add(
                "priority",
                {"critical": 1, "high": 3, "medium": 5, "low": 7, "someday": 9}[
                    task.manual_priority.value
                ],
            )
            if task.tags:
                todo.add("categories", [tag.name for tag in task.tags])
            if task.scheduled_start:
                todo.add("dtstart", task.scheduled_start.replace(tzinfo=UTC))
            if task.deadline:
                todo.add("due", task.deadline.replace(tzinfo=UTC))
            if task.status == TaskStatus.completed:
                todo.add("status", "COMPLETED")
                if task.completed_at:
                    todo.add("completed", task.completed_at.replace(tzinfo=UTC))
            else:
                todo.add("status", "NEEDS-ACTION")
            calendar.add_component(todo)
    return calendar.to_ical()
