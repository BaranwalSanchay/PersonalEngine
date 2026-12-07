"""Explicit Telegram capture attributes and discoverable command help."""

import re
from datetime import UTC, date, datetime, timedelta
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import ActivityLog, CaptureRecord, Event, Project, TaskList, User
from app.routes.capture import existing_capture
from app.services import TaskService
from app.services.parser_service import CapturePreview, parse_capture
from app.services.project_service import ProjectService
from app.services.recurrence_service import RecurrenceService
from app.services.reminder_service import ReminderService
from telegram import InlineKeyboardButton, InlineKeyboardMarkup

PUBLIC_COMMANDS = {
    "task": "addtask",
    "remind": "addreminder",
    "tasks": "showtasks",
    "today": "schedule",
    "diaryshow": "showdiary",
    "projects": "showprojects",
    "project": "addproject",
    "lists": "showlists",
    "list": "addlist",
}


def internal_command(name: str) -> str:
    name = name.strip().lower()
    return {
        public: internal
        for internal, public in PUBLIC_COMMANDS.items()
        if internal != "today"
    }.get(name, name)


COMMANDS = [
    ("help", "Command syntax, attributes, and examples"),
    ("dates", "Exact dates and 24-hour time examples"),
    ("addtask", "Add a task with dates, priority, tags, project, and list"),
    ("addreminder", "Add a reminder with a date and time"),
    ("event", "Add an event with time, duration, and location"),
    ("showtasks", "Show all current tasks with titles, dates, and times"),
    ("schedule", "Today's tasks, reminders, and events with local times"),
    ("think", "Write in today's or tomorrow's ThoughtBox diary"),
    ("showdiary", "Read today's or tomorrow's ThoughtBox diary"),
    ("cancel", "Leave the ThoughtBox writing prompt"),
    ("showprojects", "Show available project names"),
    ("addproject", "Create a project with optional description and dates"),
    ("showlists", "Show available task list names"),
    ("addlist", "Create a task list"),
    ("tags", "Show available tags"),
    ("done", "Choose a task to mark complete"),
]

HELP = """Engine • Quick guide

VIEW YOUR DAY
/schedule — today's tasks, reminders, and events, with local times

ADD SOMETHING
/addtask — a task
/addreminder — a reminder
/event — a calendar event

Example:
/addtask Write report | due=2026-11-05 20:00 | priority=high

COMPLETE A TASK
/done — choose a task from the buttons
/showtasks — all open tasks with titles, dates, and times; /done ID also works

WRITE YOUR DIARY
/think — choose Today or Tomorrow, then reply with text
/think YYYY-MM-DD — write in a specific date's diary page
/showdiary — read Today or Tomorrow's ThoughtBox contents
/cancel — leave the writing prompt

Choose a guide below for steps, fields, and examples.
/dates explains exact dates and 24-hour times.
/showprojects, /showlists, /tags show available names.
/addproject NAME creates a project; /addlist NAME creates a task list.
/help opens this guide.
"""

FIELDS = {
    "task": {
        "due",
        "start",
        "end",
        "priority",
        "status",
        "duration",
        "tags",
        "project",
        "list",
        "context",
        "description",
        "repeat",
        "remind",
        "channel",
    },
    "remind": {
        "at",
        "priority",
        "tags",
        "project",
        "list",
        "context",
        "description",
        "channel",
    },
    "event": {
        "start",
        "end",
        "duration",
        "location",
        "description",
        "project",
        "remind",
        "channel",
    },
}

FIELD_HELP = {
    "tasks": """Current tasks

/showtasks shows all open tasks with their IDs and titles.
Due dates and scheduled start/end times use your Engine timezone.
Tasks without dates are marked No date set. Completed and cancelled tasks are hidden.
Long lists continue in additional messages.
Use /addtask to create a task and /done to complete one.
""",
    "schedule": """Today's schedule

/schedule shows today's tasks, reminders, and events with names and local times.
Tasks include due dates and scheduled times; events include start and end times.
All-day and overnight events are included. Reminders use their snoozed time, if set.
Long schedules continue in additional messages.
""",
    "project": """Create a project

/addproject Website launch
/addproject Website launch | description=Publish the new site | target=2026-11-30

Optional fields: description, status (active, paused, completed),
start and target (YYYY-MM-DD). Names can contain spaces, up to 255 characters.
Use /showprojects to see names, then attach tasks with:
/addtask Draft homepage | project=Website launch
""",
    "list": """Create a task list

/addlist Personal errands

Names can contain spaces, up to 255 characters.
Use /showlists to see names, then attach tasks with:
/addtask Buy groceries | list=Personal errands
""",
    "task": """Add a task

1. Type /addtask followed by the title.
2. Add optional fields using | field=value.
3. Send it and check the confirmation. Use Undo if needed.

EXAMPLES
/addtask Buy groceries
/addtask Write report | due=tomorrow 20:00 | priority=high
/addtask Read chapter | due=2026-11-05 19:30 | duration=45 | tags=reading

OPTIONAL FIELDS
due, start, end, remind: date and time (see /dates)
priority: critical, high, medium, low, someday
status: inbox, planned, in_progress, waiting, blocked, deferred
duration: estimated minutes, 1–1440
tags: comma-separated names; missing tags are created
project, list: existing names (see /showprojects and /showlists)
context, description: text
repeat: daily, weekdays, monthly, yearly, or a weekday; requires due
remind also accepts 0m, 30m, 2h, or 1d before due (or start if no due).
channel: in_app, browser, or telegram; requires remind

Names may contain spaces; no quotes are needed.
When you use fields, the title before the first | stays exactly as typed.
""",
    "remind": """Add a reminder

1. Type /addreminder followed by what to remember.
2. Set the time with | at=DATE TIME.
3. Send it and check the saved date and time.

EXAMPLES
/addreminder Call home | at=today 20:00
/addreminder Renew membership | at=2026-11-05 09:30

REQUIRED
at: a date and time (see /dates)

OPTIONAL
priority: critical, high, medium, low, someday
tags, project, list, context, description
channel: in_app, browser, or telegram; default in_app

When Telegram alerts are enabled, scheduled reminders also arrive here.
Engine or its background bot must be running, awake, and online.
""",
    "event": """Add an event

1. Type /event followed by the event title.
2. Set | start=DATE TIME.
3. Add duration in minutes or an end date/time, then send.

EXAMPLES
/event Team meeting | start=tomorrow 15:00 | duration=60
/event Appointment | start=2026-11-05 14:30 | end=2026-11-05 15:15 | location=Clinic

REQUIRED
start: a date and time (see /dates)

OPTIONAL
end: a date and time, OR duration: minutes, 1–1440
Default duration: 60 minutes
location, description, project
remind: a date/time, or 10m, 30m, 2h, or 1d before the start
channel: in_app, browser, or telegram; requires remind

/event Meeting | start=tomorrow 15:00 | remind=30m
No reminder is created unless you set remind.
""",
    "dates": """Dates and times

USE AN EXACT DATE
1. Enter the date as YYYY-MM-DD (year-month-day).
2. Add a space and a 24-hour time as HH:MM.
3. Put it after due=, at=, start=, end=, or remind=.

Example: 2026-11-05 20:00 means 5 November 2026 at 8 PM.

COPYABLE EXAMPLES
/addtask Submit report | due=2026-11-05 20:00
/addreminder Call home | at=2026-11-05 09:30
/event Appointment | start=2026-11-05 14:30 | duration=45

RELATIVE DATES ALSO WORK
today 09:30
tomorrow 20:00
monday 14:00
Optional typing shortcuts: tod = today; tom = tomorrow.

TIME FORMAT
00:00 = midnight; 12:00 = noon; 20:00 = 8 PM.
Use 00:00 through 23:59. AM/PM times such as 8 PM also work.
Always include a date and a time for explicit date fields.
For a diary page, use only the date: /think 2026-11-05.
Times without an offset use your Engine timezone. Relative dates use the
day the message was sent, including messages processed after reconnecting.
""",
    "think": """ThoughtBox

WRITE YOUR DIARY

1. Send /think.
2. Choose Today or Tomorrow.
3. Reply to the dated prompt with your diary text.

CHOOSE ANOTHER DATE
Send /think YYYY-MM-DD, for example /think 2026-11-05.
/think today and /think tomorrow also work directly.

One reply appends one entry to the chosen page, preserving existing writing.
Each non-empty line becomes a bullet. Start a sub-point with '- '.
Existing bullets are kept as bullets.
Each new entry continues on the next line, without an extra blank line.

Example reply:
This is main pointer
- this is sub

Send /think again to add another entry. Use /cancel to leave the prompt.

READ YOUR DIARY
/showdiary — choose Today or Tomorrow to read your ThoughtBox page.
/showdiary today and /showdiary tomorrow open a page directly.
""",
    "diaryshow": """Read ThoughtBox

1. Send /showdiary.
2. Choose Today or Tomorrow to read that diary page.
3. Use the page buttons to read longer entries.

/showdiary today and /showdiary tomorrow open a page directly.
Use /think to add writing to your diary.
""",
}


def help_text(topic: str = "") -> str:
    return FIELD_HELP.get(internal_command(topic), HELP)


def help_keyboard() -> InlineKeyboardMarkup:
    topics = [
        ("Tasks", "task"),
        ("Reminders", "remind"),
        ("Events", "event"),
        ("Schedule", "schedule"),
        ("Current tasks", "tasks"),
        ("Dates & times", "dates"),
        ("ThoughtBox", "think"),
        ("Projects", "project"),
        ("Task lists", "list"),
        ("All commands", "home"),
    ]
    buttons = [
        InlineKeyboardButton(label, callback_data=f"guide:{topic}")
        for label, topic in topics
    ]
    return InlineKeyboardMarkup([buttons[i : i + 2] for i in range(0, len(buttons), 2)])


def command_name(text: str) -> str:
    parts = text.split(maxsplit=1)
    return internal_command(parts[0].split("@")[0].lstrip("/")) if parts else ""


def create_collection(session: Session, user: User, kind: str, argument: str) -> str:
    if not argument:
        return help_text(kind)
    parts = argument.split("|")
    name = parts[0].strip()
    if not name or len(name) > 255 or len(argument) > 5000:
        raise ValueError("Use a name of 1–255 characters; message limit is 5000")
    fields = {}
    for part in parts[1:]:
        key, separator, value = part.strip().partition("=")
        key, value = key.strip().lower(), value.strip()
        if (
            kind != "project"
            or key not in {"description", "status", "start", "target"}
            or not separator
            or not value
            or key in fields
        ):
            raise ValueError(
                f"Invalid or repeated attribute. Use /help {PUBLIC_COMMANDS[kind]}"
            )
        fields[key] = value
    model = Project if kind == "project" else TaskList
    existing = session.scalar(
        select(model).where(
            model.user_id == user.id, func.lower(model.name) == name.lower()
        )
    )
    if existing:
        raise ValueError(f"A {kind} with this name already exists: {existing.name}")
    for key in ("start", "target"):
        if key in fields:
            try:
                fields[f"{key}_date"] = date.fromisoformat(fields.pop(key))
            except ValueError as error:
                raise ValueError(f"Use YYYY-MM-DD for {key}") from error
    if kind == "project":
        item = ProjectService(session, user.id).create(name=name, **fields)
    else:
        item = TaskList(user_id=user.id, name=name)
        session.add(item)
        session.commit()
    return f"Created {kind}: {item.name}\nUse /addtask TITLE | {kind}={item.name}"


def parse_fields(text: str) -> tuple[str, str, dict[str, str]]:
    kind = command_name(text)
    if kind not in FIELDS:
        raise ValueError("Use /addtask, /addreminder, or /event with attributes")
    parts = text.split("|")
    head = parts[0].split(maxsplit=1)
    title = head[1].strip() if len(head) == 2 else ""
    if not title or len(title) > 500 or len(text) > 5000:
        raise ValueError("Enter a title of 1–500 characters; message limit is 5000")
    attributes = {}
    for part in parts[1:]:
        key, separator, value = part.strip().partition("=")
        key, value = key.strip().lower(), value.strip()
        if not separator or not value:
            raise ValueError("Use | key=value for each attribute")
        if key not in FIELDS[kind]:
            public = PUBLIC_COMMANDS.get(kind, kind)
            raise ValueError(f"Unknown /{public} attribute: {key}. Use /help {public}")
        if key in attributes:
            raise ValueError(f"Attribute repeated: {key}")
        attributes[key] = value
    return kind, title, attributes


def parse_when(value: str, timezone: str, captured_at: datetime | None) -> datetime:
    if re.match(r"^\d{4}-\d{2}-\d{2}[T ]\d", value):
        try:
            when = datetime.fromisoformat(value)
        except ValueError:
            pass  # The shared parser also accepts an exact date with AM/PM.
        else:
            return when.replace(tzinfo=when.tzinfo or ZoneInfo(timezone)).astimezone(
                UTC
            )
    parsed = parse_capture(f"task: Placeholder {value}", timezone, now=captured_at)
    if parsed.deadline is None or parsed.ambiguities or parsed.title != "Placeholder":
        raise ValueError(
            "Use a date and time, e.g. tomorrow 20:00 or 2026-11-05 20:00. "
            "See /dates for steps and examples."
        )
    return parsed.deadline


def named_id(session: Session, user: User, model, value: str | None):
    if value is None:
        return None
    statement = select(model).where(
        model.user_id == user.id, func.lower(model.name) == value.lower()
    )
    if model is Project:
        statement = statement.where(Project.archived.is_(False))
    matches = session.scalars(statement.limit(2)).all()
    if len(matches) != 1:
        raise ValueError(f"Choose an existing, unambiguous {model.__name__}: {value}")
    return matches[0].id


def structured_capture(
    session: Session,
    user: User,
    text: str,
    request_id: UUID | None,
    captured_at: datetime | None,
) -> dict:
    kind, title, attrs = parse_fields(text)
    channel = attrs.get("channel", "in_app")
    if channel not in {"in_app", "browser", "telegram"}:
        raise ValueError("channel must be in_app, browser, or telegram")
    if "channel" in attrs and kind != "remind" and "remind" not in attrs:
        raise ValueError("channel requires a remind date/time")
    relative_to = None
    offset_minutes = None
    relative = re.fullmatch(r"(\d+)\s*([mhd])", attrs.get("remind", ""), re.I)
    if relative:
        offset_minutes = (
            int(relative[1]) * {"m": 1, "h": 60, "d": 1440}[relative[2].lower()]
        )
        if offset_minutes > 525600:
            raise ValueError("remind offset must be at most 525600 minutes")
        relative_to = (
            "start_at"
            if kind == "event"
            else "deadline"
            if "due" in attrs
            else "scheduled_start"
        )
        anchor_field = "due" if relative_to == "deadline" else "start"
        if anchor_field not in attrs:
            raise ValueError("Relative remind needs a due or start date/time")
    dates = {
        field: parse_when(attrs[field], user.timezone, captured_at)
        for field in ("due", "start", "end", "at", "remind")
        if field in attrs and not (field == "remind" and relative)
    }
    if relative:
        dates["remind"] = dates[anchor_field] - timedelta(minutes=offset_minutes)
    if "end" in dates and "start" not in dates:
        raise ValueError("end requires start")
    if "end" in dates and dates["end"] <= dates["start"]:
        raise ValueError("end must be after start")
    if kind == "remind" and "at" not in dates:
        raise ValueError("/addreminder requires | at=DATE TIME")
    if kind == "event" and "start" not in dates:
        raise ValueError("/event requires | start=DATE TIME")
    if kind == "event" and "end" in dates and "duration" in attrs:
        raise ValueError("Choose end or duration, not both")
    duration = None
    if "duration" in attrs:
        if not attrs["duration"].isdigit() or not 1 <= int(attrs["duration"]) <= 1440:
            raise ValueError("duration must be minutes from 1 to 1440")
        duration = int(attrs["duration"])
    repeat = attrs.get("repeat", "").lower()
    repeat_map = {
        "daily": "daily",
        "weekdays": "weekdays",
        "monthly": "monthly",
        "yearly": "yearly",
    }
    weekdays = {
        name: code
        for name, code in zip(
            (
                "monday",
                "tuesday",
                "wednesday",
                "thursday",
                "friday",
                "saturday",
                "sunday",
            ),
            ("MO", "TU", "WE", "TH", "FR", "SA", "SU"),
            strict=True,
        )
    }
    if repeat and (repeat not in repeat_map and repeat not in weekdays):
        raise ValueError(
            "repeat must be daily, weekdays, monthly, yearly, or a weekday"
        )
    if repeat and "due" not in dates:
        raise ValueError("repeat requires a due date/time")
    status = attrs.get("status", "inbox")
    if status not in {
        "inbox",
        "planned",
        "in_progress",
        "waiting",
        "blocked",
        "deferred",
    }:
        raise ValueError(
            "Choose an active task status; use /done ID to complete a task"
        )
    tags = sorted(
        {
            tag.strip().lstrip("#").lower()
            for tag in attrs.get("tags", "").split(",")
            if tag.strip()
        }
    )
    if len(tags) > 50 or any(not tag or len(tag) > 100 for tag in tags):
        raise ValueError("Use at most 50 tags, each 1–100 characters")
    project_id = named_id(session, user, Project, attrs.get("project"))
    list_id = named_id(session, user, TaskList, attrs.get("list"))
    preview = CapturePreview(
        raw_text=text,
        title=title,
        kind="reminder" if kind == "remind" else kind,
        priority=attrs.get("priority", "medium").lower(),
        tags=tags,
        project=attrs.get("project"),
        context=attrs.get("context"),
        deadline=dates.get("due"),
        scheduled_start=dates.get("start"),
        reminder_at=dates.get("at") or dates.get("remind"),
        estimated_minutes=duration,
        recurrence=repeat or None,
        suggested_action="create",
    )
    previous = existing_capture(session, user.id, request_id, text)
    if previous is not None:
        return {"created": previous, "preview": preview}
    try:
        if kind in {"task", "remind"}:
            task = TaskService(session, user.id).create(
                title,
                description=attrs.get("description", ""),
                status=status,
                priority=preview.priority,
                project_id=project_id,
                task_list_id=list_id,
                tag_names=tags,
                context=preview.context,
                deadline=dates.get("due"),
                scheduled_start=dates.get("start"),
                scheduled_end=dates.get("end"),
                estimated_minutes=duration,
                commit=False,
            )
            task.source = "telegram"
            item = task
            if repeat:
                RecurrenceService(session, user.id).create(
                    task.id,
                    kind=repeat_map.get(repeat, "selected_weekdays"),
                    timezone=user.timezone,
                    weekdays=[weekdays[repeat]] if repeat in weekdays else None,
                    commit=False,
                )
            reminder_at = dates.get("at") or dates.get("remind")
            if reminder_at:
                reminder = ReminderService(session, user.id).create(
                    title=title,
                    task_id=task.id,
                    scheduled_at=reminder_at,
                    relative_to=relative_to,
                    offset_minutes=offset_minutes,
                    channel=channel,
                    commit=False,
                )
                if kind == "remind":
                    item = reminder
        else:
            location = attrs.get("location")
            if location and len(location) > 500:
                raise ValueError("location must have at most 500 characters")
            item = Event(
                user_id=user.id,
                title=title,
                description=attrs.get("description", ""),
                start_at=dates["start"],
                end_at=dates.get("end")
                or dates["start"] + timedelta(minutes=duration or 60),
                location=location,
                project_id=project_id,
            )
            session.add(item)
            session.flush()
            session.add(
                ActivityLog(
                    user_id=user.id,
                    event_id=item.id,
                    action="event_created",
                    details="Telegram capture",
                )
            )
            if "remind" in dates:
                ReminderService(session, user.id).create(
                    title=title,
                    event_id=item.id,
                    scheduled_at=dates["remind"],
                    relative_to=relative_to,
                    offset_minutes=offset_minutes,
                    channel=channel,
                    commit=False,
                )
        record = CaptureRecord(
            user_id=user.id,
            raw_text=text,
            source="telegram",
            kind=preview.kind,
            item_id=item.id,
            undo_token=uuid4().hex,
            client_request_id=str(request_id) if request_id else None,
        )
        session.add(record)
        session.commit()
    except Exception:
        session.rollback()
        raise
    return {
        "created": {
            "kind": record.kind,
            "id": record.item_id,
            "undo_token": record.undo_token,
        },
        "preview": preview,
    }
