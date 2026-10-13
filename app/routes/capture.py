"""Shared capture API and quick-add page."""

import hashlib
import json
from datetime import datetime, timedelta
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_session, utc_now
from app.models import (
    ActivityLog,
    CaptureRecord,
    Event,
    Project,
    Reminder,
    ReminderStatus,
    Task,
    User,
)
from app.routes.web import local_user, templates
from app.services import TaskService
from app.services.parser_service import CapturePreview, parse_capture
from app.services.recurrence_service import RecurrenceService
from app.services.reminder_service import ReminderService

router = APIRouter()


class CaptureInput(BaseModel):
    raw_text: str = Field(min_length=1, max_length=5000)
    source: str = Field(default="web", max_length=50)
    auto_create: bool = False
    request_id: UUID | None = None
    captured_at: datetime | None = None


class SaveInput(BaseModel):
    preview: CapturePreview
    source: str = Field(default="web", max_length=50)
    reviewed: bool = False
    inbox_fallback: bool = False
    request_id: UUID | None = None


class CaptureConflict(ValueError):
    """A replay key was reused for different capture text."""


def fingerprint(data: SaveInput) -> str:
    payload = data.model_dump(mode="json", exclude={"request_id"})
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(encoded).hexdigest()


def existing_capture(
    session: Session,
    user_id: int,
    request_id: UUID | None,
    raw_text: str,
    request_fingerprint: str | None = None,
) -> dict | None:
    if request_id is None:
        return None
    record = session.scalar(
        select(CaptureRecord).where(
            CaptureRecord.user_id == user_id,
            CaptureRecord.client_request_id == str(request_id),
        )
    )
    if record is None:
        return None
    if record.raw_text != raw_text or (
        request_fingerprint
        and record.request_fingerprint
        and record.request_fingerprint != request_fingerprint
    ):
        raise CaptureConflict("Request ID already belongs to a different capture")
    return {
        "kind": record.kind,
        "id": record.item_id,
        "undo_token": record.undo_token,
        "duplicate": True,
    }


def save_preview(session: Session, user_id: int, data: SaveInput) -> dict:
    preview = data.preview
    signature = fingerprint(data)
    previous = existing_capture(
        session, user_id, data.request_id, preview.raw_text, signature
    )
    if previous is not None:
        return previous
    if data.inbox_fallback:
        raw = preview.raw_text.strip()
        item = TaskService(session, user_id).create(
            raw[:500], description=raw if len(raw) > 500 else "", commit=False
        )
        item.source = data.source
        token = uuid4().hex
        session.add(
            CaptureRecord(
                user_id=user_id,
                undo_token=token,
                client_request_id=str(data.request_id) if data.request_id else None,
                request_fingerprint=signature if data.request_id else None,
                source=data.source,
                raw_text=preview.raw_text,
                kind="task",
                item_id=item.id,
            )
        )
        session.commit()
        return {"kind": "task", "id": item.id, "undo_token": token, "fallback": True}
    if preview.ambiguities and not data.reviewed:
        raise ValueError("Resolve preview ambiguities before saving")
    if not preview.title.strip():
        raise ValueError("Title is required")
    if preview.kind not in ("task", "event", "reminder"):
        raise ValueError("Unknown capture type")
    if preview.kind != "task" and preview.recurrence:
        raise ValueError("Recurrence is supported for tasks")
    if preview.recurrence and preview.deadline is None:
        raise ValueError("Recurrence needs a deadline")
    project_id = None
    if preview.project:
        project = session.scalar(
            select(Project).where(
                Project.user_id == user_id,
                Project.name.ilike(preview.project),
                Project.archived.is_(False),
            )
        )
        if project is None:
            raise ValueError("Project was not found")
        project_id = project.id
    kind = preview.kind
    if kind == "task":
        item = TaskService(session, user_id).create(
            preview.title,
            priority=preview.priority,
            deadline=preview.deadline,
            context=preview.context,
            project_id=project_id,
            tag_names=preview.tags,
            estimated_minutes=preview.estimated_minutes,
            commit=False,
        )
        item.source = data.source
        if preview.recurrence:
            kind_map = {
                "day": "daily",
                "weekday": "weekdays",
                "month": "monthly",
                "year": "yearly",
            }
            recurrence_kind = kind_map.get(preview.recurrence, "selected_weekdays")
            day_codes = {
                "monday": "MO",
                "tuesday": "TU",
                "wednesday": "WE",
                "thursday": "TH",
                "friday": "FR",
                "saturday": "SA",
                "sunday": "SU",
            }
            weekdays = (
                [day_codes[preview.recurrence]]
                if recurrence_kind == "selected_weekdays"
                else None
            )
            RecurrenceService(session, user_id).create(
                item.id,
                kind=recurrence_kind,
                timezone=session.get(User, user_id).timezone,
                weekdays=weekdays,
                commit=False,
            )
        if preview.reminder_at:
            ReminderService(session, user_id).create(
                title=preview.title,
                task_id=item.id,
                scheduled_at=preview.reminder_at,
                commit=False,
            )
    elif kind == "event":
        if preview.scheduled_start is None:
            raise ValueError("Event needs a start time")
        item = Event(
            user_id=user_id,
            title=preview.title,
            start_at=preview.scheduled_start,
            end_at=preview.scheduled_start
            + timedelta(minutes=preview.estimated_minutes or 60),
            description="",
            project_id=project_id,
        )
        session.add(item)
        session.flush()
        session.add(
            ActivityLog(
                user_id=user_id,
                event_id=item.id,
                action="event_created",
                details="Quick capture",
            )
        )
    elif kind == "reminder":
        if preview.reminder_at is None:
            raise ValueError("Reminder needs a date and time")
        task = TaskService(session, user_id).create(
            preview.title, project_id=project_id, commit=False
        )
        task.source = data.source
        item = ReminderService(session, user_id).create(
            title=preview.title,
            task_id=task.id,
            scheduled_at=preview.reminder_at,
            commit=False,
        )
    else:
        raise ValueError("Unknown capture type")
    token = uuid4().hex
    session.add(
        CaptureRecord(
            user_id=user_id,
            undo_token=token,
            client_request_id=str(data.request_id) if data.request_id else None,
            request_fingerprint=signature if data.request_id else None,
            source=data.source,
            raw_text=preview.raw_text,
            kind=kind,
            item_id=item.id,
        )
    )
    session.commit()
    return {"kind": kind, "id": item.id, "undo_token": token}


def save_with_replay(session: Session, user_id: int, data: SaveInput) -> dict:
    try:
        return save_preview(session, user_id, data)
    except IntegrityError:
        session.rollback()
        previous = existing_capture(
            session,
            user_id,
            data.request_id,
            data.preview.raw_text,
            fingerprint(data),
        )
        if previous is not None:
            return previous
        raise


def capture_text(
    session: Session,
    user: User,
    raw_text: str,
    source: str,
    auto_create: bool,
    original_text: str | None = None,
    request_id: UUID | None = None,
    captured_at: datetime | None = None,
) -> dict:
    if captured_at is not None and captured_at.tzinfo is None:
        raise ValueError("captured_at needs a timezone offset")
    preview = parse_capture(raw_text, user.timezone, now=captured_at)
    if original_text is not None:
        preview.raw_text = original_text
    if (
        preview.project
        and session.scalar(
            select(Project.id).where(
                Project.user_id == user.id,
                Project.name.ilike(preview.project),
                Project.archived.is_(False),
            )
        )
        is None
    ):
        preview.ambiguities.append("Project was not found")
        preview.suggested_action = "inbox"
    if auto_create:
        return {
            "preview": preview,
            "created": save_with_replay(
                session,
                user.id,
                SaveInput(
                    preview=preview,
                    source=source,
                    inbox_fallback=preview.suggested_action != "create",
                    request_id=request_id,
                ),
            ),
        }
    return {"preview": preview, "created": None}


@router.post("/api/capture")
def capture(body: CaptureInput, session: Session = Depends(get_session)):
    user = local_user(session)
    try:
        return capture_text(
            session,
            user,
            body.raw_text,
            body.source,
            body.auto_create,
            request_id=body.request_id,
            captured_at=body.captured_at,
        )
    except CaptureConflict as error:
        session.rollback()
        raise HTTPException(409, str(error)) from error
    except (ValueError, KeyError) as error:
        session.rollback()
        raise HTTPException(422, str(error)) from error


@router.post("/api/capture/save")
def save(body: SaveInput, session: Session = Depends(get_session)):
    try:
        return save_with_replay(session, local_user(session).id, body)
    except CaptureConflict as error:
        session.rollback()
        raise HTTPException(409, str(error)) from error
    except (ValueError, LookupError) as error:
        session.rollback()
        raise HTTPException(422, str(error)) from error


@router.post("/api/capture/{token}/undo")
def undo(token: str, session: Session = Depends(get_session)):
    user = local_user(session)
    record = session.scalar(
        select(CaptureRecord).where(
            CaptureRecord.user_id == user.id, CaptureRecord.undo_token == token
        )
    )
    if record is None or record.undone_at is not None:
        raise HTTPException(404, "Capture not found")
    if record.kind == "task":
        task = session.get(Task, record.item_id)
        if task is None or task.user_id != user.id:
            raise HTTPException(404, "Task not found")
        tasks = [task]
        if task.recurrence_rule_id:
            recurrence = RecurrenceService(session, user.id)
            recurrence.deactivate(task.recurrence_rule_id)
            tasks = recurrence.instances(task.recurrence_rule_id)
        for instance in tasks:
            for reminder in session.scalars(
                select(Reminder).where(
                    Reminder.user_id == user.id, Reminder.task_id == instance.id
                )
            ):
                reminder.status = ReminderStatus.cancelled
            TaskService(session, user.id).cancel(instance.id)
    elif record.kind == "reminder":
        reminder = session.get(Reminder, record.item_id)
        if reminder is None or reminder.user_id != user.id:
            raise HTTPException(404, "Reminder not found")
        ReminderService(session, user.id).cancel(reminder.id)
        TaskService(session, user.id).cancel(reminder.task_id)
    elif record.kind == "event":
        event = session.get(Event, record.item_id)
        if event is None or event.user_id != user.id:
            raise HTTPException(404, "Event not found")
        for reminder in session.scalars(
            select(Reminder).where(
                Reminder.user_id == user.id, Reminder.event_id == event.id
            )
        ):
            session.delete(reminder)
        for activity in session.scalars(
            select(ActivityLog).where(
                ActivityLog.user_id == user.id, ActivityLog.event_id == event.id
            )
        ):
            activity.event_id = None
        session.delete(event)
    record.undone_at = utc_now()
    session.commit()
    return {"undone": True}


@router.get("/quick-add")
def quick_add(request: Request, session: Session = Depends(get_session)):
    user = local_user(session)
    projects = list(
        session.scalars(
            select(Project)
            .where(Project.user_id == user.id, Project.archived.is_(False))
            .order_by(Project.name)
        )
    )
    return templates.TemplateResponse(
        request,
        "quick_add.html",
        {
            "page_title": "Quick add",
            "active_nav": "quick_add",
            "voice_enabled": get_settings().enable_voice,
            "projects": projects,
        },
    )
