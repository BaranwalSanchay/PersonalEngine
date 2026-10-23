"""Internal calendar page and scheduling endpoints."""

import re
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_session
from app.models import (
    ActivityLog,
    Event,
    Priority,
    Project,
    Reminder,
    ReminderStatus,
    Tag,
    Task,
    TaskStatus,
)
from app.routes.web import local_user, templates
from app.services import TaskService
from app.services.calendar_service import aware, calendar_items
from app.services.reminder_service import ReminderService

router = APIRouter()


def calendar_date(value: datetime, timezone: str) -> datetime:
    if value.tzinfo is None:
        value = value.replace(tzinfo=ZoneInfo(timezone))
    return value.astimezone(UTC)


class ScheduleInput(BaseModel):
    start: datetime | None = None
    end: datetime | None = None


class CreateInput(BaseModel):
    kind: str
    title: str
    start: datetime
    end: datetime
    project_id: int | None = None
    accent_color: str | None = None


class CalendarEditInput(BaseModel):
    title: str
    start: datetime | None = None
    end: datetime | None = None
    deadline: datetime | None = None
    project_id: int | None = None
    accent_color: str | None = None


def valid_color(value: str | None) -> bool:
    return value is None or bool(re.fullmatch(r"#[0-9a-fA-F]{6}", value))


@router.get("/calendar")
def calendar_page(
    request: Request,
    project_id: int | None = None,
    kind: str = "",
    session: Session = Depends(get_session),
):
    user = local_user(session)
    if (
        project_id is not None
        and session.scalar(
            select(Project).where(Project.id == project_id, Project.user_id == user.id)
        )
        is None
    ):
        raise HTTPException(404, "Project not found")
    if kind not in ("", "task", "event"):
        raise HTTPException(422, "Choose task or event")
    projects = list(
        session.scalars(
            select(Project).where(Project.user_id == user.id).order_by(Project.name)
        )
    )
    tags = list(
        session.scalars(select(Tag).where(Tag.user_id == user.id).order_by(Tag.name))
    )
    backlog = list(
        session.scalars(
            select(Task)
            .where(
                Task.user_id == user.id,
                Task.scheduled_start.is_(None),
                Task.status.not_in((TaskStatus.completed, TaskStatus.cancelled)),
            )
            .order_by(Task.created_at.desc())
        )
    )
    return templates.TemplateResponse(
        request,
        "calendar.html",
        {
            "page_title": "Calendar",
            "active_nav": "calendar",
            "timezone": user.timezone,
            "initial_project_id": project_id or "",
            "initial_kind": kind or "event",
            "projects": projects,
            "tags": tags,
            "priorities": Priority,
            "statuses": TaskStatus,
            "backlog": backlog,
            "google_enabled": get_settings().enable_google_calendar,
            "outlook_enabled": get_settings().enable_microsoft_calendar,
        },
    )


@router.get("/api/calendar/events")
def events_feed(
    start: datetime,
    end: datetime,
    tasks: bool = True,
    deadlines: bool = True,
    reminders: bool = True,
    events: bool = True,
    completed: bool = False,
    project_id: int | None = None,
    tag: str = "",
    context: str = "",
    priority: str = "",
    status: str = "",
    session: Session = Depends(get_session),
):
    user = local_user(session)
    lower, upper = (
        calendar_date(start, user.timezone),
        calendar_date(end, user.timezone),
    )
    if upper <= lower:
        raise HTTPException(422, "End must be after start")
    try:
        return calendar_items(
            session,
            user.id,
            lower,
            upper,
            show_tasks=tasks,
            show_deadlines=deadlines,
            show_reminders=reminders,
            show_events=events,
            show_completed=completed,
            project_id=project_id,
            tag=tag,
            context=context,
            priority=priority,
            status=status,
        )
    except ValueError as error:
        raise HTTPException(422, str(error)) from error


@router.post("/api/calendar/tasks/{task_id}/schedule")
def schedule_task(
    task_id: int, values: ScheduleInput, session: Session = Depends(get_session)
):
    user = local_user(session)
    if (values.start is None) != (values.end is None):
        raise HTTPException(422, "Start and end must both be set or both be empty")
    changes = {
        "scheduled_start": calendar_date(values.start, user.timezone)
        if values.start
        else None,
        "scheduled_end": calendar_date(values.end, user.timezone)
        if values.end
        else None,
    }
    try:
        task = TaskService(session, user.id).update(task_id, **changes)
    except LookupError as error:
        raise HTTPException(404, "Task not found") from error
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    return {
        "id": task.id,
        "start": aware(task.scheduled_start).isoformat()
        if task.scheduled_start
        else None,
        "end": aware(task.scheduled_end).isoformat() if task.scheduled_end else None,
    }


@router.post("/api/calendar/create", status_code=201)
def create_item(values: CreateInput, session: Session = Depends(get_session)):
    user = local_user(session)
    title = values.title.strip()
    if not title or len(title) > 500:
        raise HTTPException(422, "Title must be 1 to 500 characters")
    start = calendar_date(values.start, user.timezone)
    end = calendar_date(values.end, user.timezone)
    if end <= start:
        raise HTTPException(422, "End must be after start")
    if (
        values.project_id is not None
        and session.scalar(
            select(Project).where(
                Project.id == values.project_id, Project.user_id == user.id
            )
        )
        is None
    ):
        raise HTTPException(422, "Project does not belong to this user")
    if not valid_color(values.accent_color):
        raise HTTPException(422, "Color must be a six-digit hex color")
    if values.kind == "task":
        task = TaskService(session, user.id).create(
            title,
            status=TaskStatus.planned,
            scheduled_start=start,
            scheduled_end=end,
            project_id=values.project_id,
            accent_color=values.accent_color,
        )
        return {"url": f"/tasks/{task.id}"}
    if values.kind == "event":
        event = Event(
            user_id=user.id,
            title=title,
            start_at=start,
            end_at=end,
            project_id=values.project_id,
            accent_color=values.accent_color,
        )
        session.add(event)
        session.flush()
        session.add(
            ActivityLog(user_id=user.id, event_id=event.id, action="event_created")
        )
        session.commit()
        return {"url": f"/calendar/events/{event.id}"}
    raise HTTPException(422, "Choose task or event")


@router.get("/api/calendar/items/{kind}/{item_id}")
def calendar_item_detail(
    kind: str, item_id: int, session: Session = Depends(get_session)
):
    user = local_user(session)
    if kind in {"task", "deadline"}:
        item = session.scalar(
            select(Task).where(Task.id == item_id, Task.user_id == user.id)
        )
        if item is None:
            raise HTTPException(404, "Task not found")
        return {
            "id": item.id,
            "kind": kind,
            "title": item.title,
            "start": aware(
                item.deadline if kind == "deadline" else item.scheduled_start
            ).isoformat()
            if (item.deadline if kind == "deadline" else item.scheduled_start)
            else "",
            "end": aware(item.scheduled_end).isoformat() if item.scheduled_end else "",
            "deadline": aware(item.deadline).isoformat() if item.deadline else "",
            "accent_color": item.accent_color
            or (item.project.accent_color if item.project else None)
            or "#455bd1",
            "project_id": item.project_id or "",
            "url": f"/tasks/{item.id}",
            "editable": item.status not in (TaskStatus.completed, TaskStatus.cancelled),
        }
    if kind == "event":
        item = session.scalar(
            select(Event).where(Event.id == item_id, Event.user_id == user.id)
        )
        if item is None or item.sync_status == "deleted":
            raise HTTPException(404, "Event not found")
        return {
            "id": item.id,
            "kind": kind,
            "title": item.title,
            "start": aware(item.start_at).isoformat(),
            "end": aware(item.end_at).isoformat(),
            "deadline": "",
            "accent_color": item.accent_color or "#2e9baa",
            "project_id": item.project_id or "",
            "url": f"/calendar/events/{item.id}",
            "editable": item.external_provider is None,
        }
    if kind == "reminder":
        item = session.scalar(
            select(Reminder).where(Reminder.id == item_id, Reminder.user_id == user.id)
        )
        if item is None:
            raise HTTPException(404, "Reminder not found")
        target_url = (
            f"/tasks/{item.task_id}"
            if item.task_id
            else f"/calendar/events/{item.event_id}"
        )
        return {
            "id": item.id,
            "kind": kind,
            "title": item.title,
            "start": aware(item.scheduled_at).isoformat(),
            "end": "",
            "deadline": "",
            "accent_color": "#d5a143",
            "project_id": "",
            "url": target_url,
            "editable": item.status
            not in (ReminderStatus.acknowledged, ReminderStatus.cancelled),
        }
    raise HTTPException(404, "Calendar item not found")


@router.post("/api/calendar/items/{kind}/{item_id}/edit")
def update_calendar_item(
    kind: str,
    item_id: int,
    values: CalendarEditInput,
    session: Session = Depends(get_session),
):
    user = local_user(session)
    title = values.title.strip()
    if not title or len(title) > 500:
        raise HTTPException(422, "Title must be 1 to 500 characters")
    if not valid_color(values.accent_color):
        raise HTTPException(422, "Color must be a six-digit hex color")
    project_id = values.project_id
    if (
        project_id is not None
        and session.scalar(
            select(Project).where(Project.id == project_id, Project.user_id == user.id)
        )
        is None
    ):
        raise HTTPException(422, "Project does not belong to this user")
    if kind in {"task", "deadline"}:
        changes = {"title": title}
        if kind == "deadline":
            if values.start is None:
                raise HTTPException(422, "Choose a deadline")
            changes["deadline"] = calendar_date(values.start, user.timezone)
        else:
            if (values.start is None) != (values.end is None):
                raise HTTPException(422, "Start and end must both be set or empty")
            changes["scheduled_start"] = (
                calendar_date(values.start, user.timezone) if values.start else None
            )
            changes["scheduled_end"] = (
                calendar_date(values.end, user.timezone) if values.end else None
            )
        changes["project_id"] = project_id
        changes["accent_color"] = values.accent_color
        try:
            task = TaskService(session, user.id).update(item_id, **changes)
        except LookupError as error:
            raise HTTPException(404, "Task not found") from error
        except ValueError as error:
            raise HTTPException(422, str(error)) from error
        return {"id": task.id, "kind": kind, "url": f"/tasks/{task.id}"}
    if kind == "event":
        event = session.scalar(
            select(Event).where(Event.id == item_id, Event.user_id == user.id)
        )
        if event is None or event.external_provider is not None:
            raise HTTPException(404, "Editable event not found")
        if values.start is None or values.end is None:
            raise HTTPException(422, "Choose an event start and end")
        start = calendar_date(values.start, user.timezone)
        end = calendar_date(values.end, user.timezone)
        if end <= start:
            raise HTTPException(422, "Event end must be after its start")
        event.title = title
        event.start_at = start
        event.end_at = end
        event.project_id = project_id
        event.accent_color = values.accent_color
        session.add(
            ActivityLog(user_id=user.id, event_id=event.id, action="event_updated")
        )
        session.commit()
        return {"id": event.id, "kind": kind, "url": f"/calendar/events/{event.id}"}
    if kind == "reminder":
        reminder = ReminderService(session, user.id).get(item_id)
        if reminder is None:
            raise HTTPException(404, "Reminder not found")
        if values.start is None:
            raise HTTPException(422, "Choose a reminder time")
        try:
            ReminderService(session, user.id).update(
                item_id,
                title=title,
                scheduled_at=calendar_date(values.start, user.timezone),
                relative_to=None,
                offset_minutes=None,
                channel=reminder.channel,
            )
        except (LookupError, ValueError) as error:
            raise HTTPException(422, str(error)) from error
        return {
            "id": item_id,
            "kind": kind,
            "url": f"/reminders/{item_id}",
        }
    raise HTTPException(404, "Calendar item not found")


@router.post("/api/calendar/items/{kind}/{item_id}/delete")
def delete_calendar_item(
    kind: str, item_id: int, session: Session = Depends(get_session)
):
    user = local_user(session)
    if kind in {"task", "deadline"}:
        try:
            TaskService(session, user.id).cancel(item_id)
        except LookupError as error:
            raise HTTPException(404, "Task not found") from error
        return {"deleted": True}
    if kind == "event":
        event = session.scalar(
            select(Event).where(Event.id == item_id, Event.user_id == user.id)
        )
        if event is None or event.external_provider is not None:
            raise HTTPException(404, "Editable event not found")
        event.sync_status = "deleted"
        session.add(
            ActivityLog(user_id=user.id, event_id=event.id, action="event_deleted")
        )
        session.commit()
        return {"deleted": True}
    if kind == "reminder":
        try:
            ReminderService(session, user.id).cancel(item_id)
        except LookupError as error:
            raise HTTPException(404, "Reminder not found") from error
        except ValueError as error:
            raise HTTPException(422, str(error)) from error
        return {"deleted": True}
    raise HTTPException(404, "Calendar item not found")


@router.post("/api/calendar/items/{kind}/{item_id}/duplicate", status_code=201)
def duplicate_calendar_item(
    kind: str, item_id: int, session: Session = Depends(get_session)
):
    user = local_user(session)
    if kind == "task" or kind == "deadline":
        original = session.scalar(
            select(Task).where(Task.id == item_id, Task.user_id == user.id)
        )
        if original is None:
            raise HTTPException(404, "Task not found")
        duplicate = TaskService(session, user.id).create(
            f"{original.title[:493]} (copy)",
            description=original.description,
            priority=original.manual_priority,
            project_id=original.project_id,
            task_list_id=original.task_list_id,
            tag_ids=[tag.id for tag in original.tags],
            context=original.context,
            deadline=original.deadline,
            scheduled_start=original.scheduled_start,
            scheduled_end=original.scheduled_end,
            estimated_minutes=original.estimated_minutes,
            accent_color=original.accent_color,
        )
        return {"id": duplicate.id, "kind": "task", "url": f"/tasks/{duplicate.id}"}
    if kind == "event":
        original = session.scalar(
            select(Event).where(Event.id == item_id, Event.user_id == user.id)
        )
        if original is None or original.external_provider is not None:
            raise HTTPException(404, "Editable event not found")
        duplicate = Event(
            user_id=user.id,
            title=f"{original.title[:493]} (copy)",
            description=original.description,
            start_at=original.start_at,
            end_at=original.end_at,
            all_day=original.all_day,
            location=original.location,
            project_id=original.project_id,
            accent_color=original.accent_color,
        )
        session.add(duplicate)
        session.flush()
        session.add(
            ActivityLog(user_id=user.id, event_id=duplicate.id, action="event_created")
        )
        session.commit()
        return {
            "id": duplicate.id,
            "kind": kind,
            "url": f"/calendar/events/{duplicate.id}",
        }
    if kind == "reminder":
        original = ReminderService(session, user.id).get(item_id)
        if original is None:
            raise HTTPException(404, "Reminder not found")
        duplicate = ReminderService(session, user.id).create(
            title=f"{original.title[:493]} (copy)",
            task_id=original.task_id,
            event_id=original.event_id,
            scheduled_at=original.scheduled_at,
            channel=original.channel,
        )
        return {
            "id": duplicate.id,
            "kind": kind,
            "url": f"/reminders/{duplicate.id}",
        }
    raise HTTPException(404, "Calendar item not found")


@router.get("/calendar/events/{event_id}")
def event_detail(
    event_id: int, request: Request, session: Session = Depends(get_session)
):
    user = local_user(session)
    event = session.scalar(
        select(Event).where(Event.id == event_id, Event.user_id == user.id)
    )
    if event is None or event.sync_status == "deleted":
        raise HTTPException(404, "Event not found")
    return templates.TemplateResponse(
        request,
        "event_detail.html",
        {
            "page_title": event.title,
            "active_nav": "calendar",
            "event": event,
            "timezone": user.timezone,
            "edit_allowed": event.external_provider is None,
        },
    )


@router.get("/calendar/events/{event_id}/edit")
def edit_event_page(
    event_id: int, request: Request, session: Session = Depends(get_session)
):
    user = local_user(session)
    event = session.scalar(
        select(Event).where(Event.id == event_id, Event.user_id == user.id)
    )
    if event is None or event.external_provider is not None:
        raise HTTPException(404, "Editable event not found")
    projects = list(
        session.scalars(
            select(Project)
            .where(Project.user_id == user.id, Project.archived.is_(False))
            .order_by(Project.name)
        )
    )
    return templates.TemplateResponse(
        request,
        "event_form.html",
        {
            "page_title": "Edit event",
            "active_nav": "calendar",
            "event": event,
            "projects": projects,
            "timezone": user.timezone,
            "error": None,
        },
    )


@router.post("/calendar/events/{event_id}/edit")
async def update_event_page(
    event_id: int, request: Request, session: Session = Depends(get_session)
):
    user = local_user(session)
    event = session.scalar(
        select(Event).where(Event.id == event_id, Event.user_id == user.id)
    )
    if event is None or event.external_provider is not None:
        raise HTTPException(404, "Editable event not found")
    form = await request.form()
    title = str(form.get("title", "")).strip()
    try:
        start = calendar_date(
            datetime.fromisoformat(str(form.get("start_at", ""))), user.timezone
        )
        end = calendar_date(
            datetime.fromisoformat(str(form.get("end_at", ""))), user.timezone
        )
        project_id = int(form["project_id"]) if form.get("project_id") else None
    except (ValueError, TypeError) as error:
        raise HTTPException(422, "Enter valid event times and project") from error
    if not title or len(title) > 500 or end <= start:
        raise HTTPException(422, "Enter a title and an end time after the start")
    if (
        project_id is not None
        and session.scalar(
            select(Project).where(Project.id == project_id, Project.user_id == user.id)
        )
        is None
    ):
        raise HTTPException(422, "Project does not belong to this user")
    color = str(form.get("accent_color", "#2e9baa"))
    if not valid_color(color):
        raise HTTPException(422, "Color must be a six-digit hex color")
    event.title = title
    event.start_at = start
    event.end_at = end
    event.description = str(form.get("description", ""))
    event.location = str(form.get("location", "")) or None
    event.project_id = project_id
    event.accent_color = color
    session.add(ActivityLog(user_id=user.id, event_id=event.id, action="event_updated"))
    session.commit()
    return RedirectResponse(f"/calendar/events/{event_id}", status_code=303)


@router.post("/calendar/events/{event_id}/delete")
def delete_event_page(event_id: int, session: Session = Depends(get_session)):
    user = local_user(session)
    event = session.scalar(
        select(Event).where(Event.id == event_id, Event.user_id == user.id)
    )
    if event is None or event.external_provider is not None:
        raise HTTPException(404, "Editable event not found")
    event.sync_status = "deleted"
    session.add(ActivityLog(user_id=user.id, event_id=event.id, action="event_deleted"))
    session.commit()
    return RedirectResponse("/calendar", status_code=303)


@router.post("/tasks/{task_id}/unschedule")
def unschedule_task(task_id: int, session: Session = Depends(get_session)):
    try:
        TaskService(session, local_user(session).id).update(
            task_id, scheduled_start=None, scheduled_end=None
        )
    except LookupError as error:
        raise HTTPException(404, "Task not found") from error
    return RedirectResponse(f"/tasks/{task_id}", status_code=303)
