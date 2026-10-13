"""Reminder management and in-app notification endpoints."""

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.db import get_session
from app.models import Event, Reminder, ReminderDelivery, ReminderStatus, Task
from app.routes.web import local_time, local_user, parse_date, templates
from app.services.reminder_service import ReminderService, utc

router = APIRouter()


def reminder_form(
    reminder=None,
    task_id: int | None = None,
    event_id: int | None = None,
    timezone: str = "Asia/Kolkata",
) -> dict:
    return {
        "title": reminder.title if reminder else "",
        "task_id": reminder.task_id if reminder else task_id or "",
        "event_id": reminder.event_id if reminder else event_id or "",
        "scheduled_at": local_time(reminder.scheduled_at, timezone) if reminder else "",
        "relative_to": reminder.relative_to if reminder else "",
        "offset_minutes": reminder.offset_minutes
        if reminder and reminder.offset_minutes is not None
        else "",
        "channel": reminder.channel if reminder else "in_app",
    }


def form_page(
    request: Request,
    session: Session,
    values: dict,
    reminder_id: int | None = None,
    error: str | None = None,
    status_code: int = 200,
):
    user = local_user(session)
    tasks = list(
        session.scalars(
            select(Task).where(Task.user_id == user.id).order_by(Task.title)
        )
    )
    events = list(
        session.scalars(
            select(Event)
            .where(Event.user_id == user.id)
            .order_by(Event.start_at.desc())
        )
    )
    return templates.TemplateResponse(
        request,
        "reminder_form.html",
        {
            "page_title": "Edit reminder" if reminder_id else "New reminder",
            "active_nav": "reminders",
            "values": values,
            "reminder_id": reminder_id,
            "tasks": tasks,
            "events": events,
            "error": error,
        },
        status_code=status_code,
    )


def fields(form: dict, timezone: str) -> dict:
    try:
        task_id = int(form["task_id"]) if form.get("task_id") else None
        event_id = int(form["event_id"]) if form.get("event_id") else None
        offset = int(form["offset_minutes"]) if form.get("offset_minutes") else None
    except ValueError as error:
        raise ValueError("Choose valid target and minutes") from error
    return {
        "title": form.get("title", ""),
        "task_id": task_id,
        "event_id": event_id,
        "scheduled_at": parse_date(form.get("scheduled_at", ""), timezone),
        "relative_to": form.get("relative_to") or None,
        "offset_minutes": offset,
        "channel": form.get("channel", "in_app"),
    }


@router.get("/reminders")
def reminders_page(request: Request, session: Session = Depends(get_session)):
    user = local_user(session)
    reminders = ReminderService(session, user.id).list()
    return templates.TemplateResponse(
        request,
        "reminders.html",
        {
            "page_title": "Reminders",
            "active_nav": "reminders",
            "reminders": reminders,
            "timezone": user.timezone,
        },
    )


@router.get("/reminders/new")
def new_reminder(
    request: Request,
    task_id: int | None = None,
    event_id: int | None = None,
    session: Session = Depends(get_session),
):
    user = local_user(session)
    return form_page(
        request,
        session,
        reminder_form(task_id=task_id, event_id=event_id, timezone=user.timezone),
    )


@router.post("/reminders")
async def create_reminder(request: Request, session: Session = Depends(get_session)):
    user = local_user(session)
    form = dict(await request.form())
    try:
        reminder = ReminderService(session, user.id).create(
            **fields(form, user.timezone)
        )
    except (ValueError, TypeError) as error:
        return form_page(request, session, form, error=str(error), status_code=422)
    return RedirectResponse(f"/reminders/{reminder.id}", status_code=303)


@router.get("/reminders/{reminder_id}")
def reminder_detail(
    reminder_id: int, request: Request, session: Session = Depends(get_session)
):
    user = local_user(session)
    reminder = ReminderService(session, user.id).get(reminder_id)
    if reminder is None:
        raise HTTPException(404, "Reminder not found")
    deliveries = list(
        session.scalars(
            select(ReminderDelivery)
            .where(
                ReminderDelivery.reminder_id == reminder_id,
                ReminderDelivery.user_id == user.id,
            )
            .order_by(ReminderDelivery.attempted_at.desc())
        )
    )
    target = (
        session.get(Task, reminder.task_id)
        if reminder.task_id
        else session.get(Event, reminder.event_id)
    )
    return templates.TemplateResponse(
        request,
        "reminder_detail.html",
        {
            "page_title": reminder.title,
            "active_nav": "reminders",
            "reminder": reminder,
            "deliveries": deliveries,
            "target": target,
            "timezone": user.timezone,
        },
    )


@router.get("/reminders/{reminder_id}/edit")
def edit_reminder(
    reminder_id: int, request: Request, session: Session = Depends(get_session)
):
    user = local_user(session)
    reminder = ReminderService(session, user.id).get(reminder_id)
    if reminder is None:
        raise HTTPException(404, "Reminder not found")
    return form_page(
        request, session, reminder_form(reminder, timezone=user.timezone), reminder_id
    )


@router.post("/reminders/{reminder_id}")
async def update_reminder(
    reminder_id: int, request: Request, session: Session = Depends(get_session)
):
    user = local_user(session)
    form = dict(await request.form())
    try:
        parsed = fields(form, user.timezone)
        parsed.pop("task_id")
        parsed.pop("event_id")
        ReminderService(session, user.id).update(reminder_id, **parsed)
    except LookupError as error:
        raise HTTPException(404, "Reminder not found") from error
    except (ValueError, TypeError) as error:
        return form_page(request, session, form, reminder_id, str(error), 422)
    return RedirectResponse(f"/reminders/{reminder_id}", status_code=303)


@router.post("/reminders/{reminder_id}/{action}")
async def reminder_action(
    reminder_id: int,
    action: str,
    request: Request,
    session: Session = Depends(get_session),
):
    user = local_user(session)
    service = ReminderService(session, user.id)
    form = dict(await request.form())
    try:
        if action == "snooze":
            until = parse_date(form.get("snoozed_until", ""), user.timezone)
            if until is None:
                raise ValueError("Choose a snooze time")
            service.snooze(reminder_id, until)
        elif action == "acknowledge":
            service.acknowledge(reminder_id)
        elif action == "cancel":
            service.cancel(reminder_id)
        else:
            raise HTTPException(404, "Action not found")
    except LookupError as error:
        raise HTTPException(404, "Reminder not found") from error
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    return RedirectResponse(f"/reminders/{reminder_id}", status_code=303)


@router.post("/api/reminders/{reminder_id}/complete")
def complete_reminder(reminder_id: int, session: Session = Depends(get_session)):
    try:
        reminder = ReminderService(session, local_user(session).id).complete(
            reminder_id
        )
    except LookupError as error:
        raise HTTPException(404, "Reminder not found") from error
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    return {"id": reminder.id, "completed": True, "status": reminder.status.value}


@router.get("/api/notifications")
def notifications(session: Session = Depends(get_session)):
    user = local_user(session)
    reminders = list(
        session.scalars(
            select(Reminder)
            .where(
                Reminder.user_id == user.id,
                or_(
                    and_(
                        Reminder.status == ReminderStatus.sent,
                        Reminder.acknowledged_at.is_(None),
                    ),
                    and_(
                        Reminder.status == ReminderStatus.failed,
                        Reminder.escalation_level > 0,
                    ),
                ),
            )
            .order_by(Reminder.sent_at.desc())
        )
    )
    return [
        {
            "id": item.id,
            "title": item.title,
            "status": item.status.value,
            "scheduled_at": utc(item.scheduled_at).isoformat(),
            "sent_at": utc(item.sent_at).isoformat() if item.sent_at else None,
            "url": f"/reminders/{item.id}"
            if item.status == ReminderStatus.failed
            else f"/tasks/{item.task_id}"
            if item.task_id
            else f"/calendar/events/{item.event_id}",
            "browser": item.channel == "browser",
        }
        for item in reminders
    ]


@router.post("/api/notifications/{reminder_id}/ack")
def acknowledge_notification(reminder_id: int, session: Session = Depends(get_session)):
    try:
        ReminderService(session, local_user(session).id).acknowledge(reminder_id)
    except LookupError as error:
        raise HTTPException(404, "Reminder not found") from error
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    return {"ok": True}
