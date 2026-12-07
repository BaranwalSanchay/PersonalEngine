"""Reviewable daily plans and explicit task scheduling actions."""

from datetime import UTC, date, datetime, time, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_session
from app.models import (
    ActivityLog,
    Event,
    Reminder,
    ReminderStatus,
    Task,
    TaskStatus,
    ThoughtPage,
)
from app.repositories import TaskRepository
from app.routes.web import local_user, templates
from app.services import TaskService
from app.services.calendar_service import aware, calendar_items
from app.services.reminder_service import ReminderService
from app.services.scheduling_service import (
    DEFAULT_END,
    DEFAULT_START,
    fingerprint,
    next_slot,
    propose_day,
)

router = APIRouter()


def parse_day(value: str, timezone: str) -> date:
    if not value:
        return datetime.now(ZoneInfo(timezone)).date()
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise HTTPException(422, "Choose a valid date") from exc


def plan_page(
    request: Request,
    session: Session,
    day: date,
    error: str = "",
    status_code: int = 200,
):
    user = local_user(session)
    proposals = propose_day(session, user, day)
    zone = ZoneInfo(user.timezone)
    lower = datetime.combine(day, time.min, zone).astimezone(UTC)
    upper = datetime.combine(day + timedelta(days=1), time.min, zone).astimezone(UTC)
    agenda = calendar_items(session, user.id, lower, upper)
    children_by_parent: dict[int, list[Task]] = {}
    for task in TaskRepository(session, user.id).list():
        if task.parent_task_id and task.status != TaskStatus.cancelled:
            children_by_parent.setdefault(task.parent_task_id, []).append(task)

    def task_children(task_id: int, depth: int = 0) -> list[dict]:
        if depth >= 16:
            return []
        return [
            {"title": child.title, "children": task_children(child.id, depth + 1)}
            for child in children_by_parent.get(task_id, [])
        ]

    for entry in agenda:
        if entry["extendedProps"]["kind"] == "task":
            entry["subtasks_preview"] = task_children(entry["extendedProps"]["itemId"])
        if entry["extendedProps"]["kind"] == "event":
            event = session.get(Event, entry["extendedProps"]["itemId"])
            entry["locked"] = bool(event.external_provider or event.all_day)
            entry["description"] = event.description
    thought = session.scalar(
        select(ThoughtPage).where(
            ThoughtPage.user_id == user.id, ThoughtPage.entry_date == day
        )
    )
    targets = [
        {"kind": "task", "id": task.id, "title": task.title}
        for task in TaskRepository(session, user.id).list()
        if task.status not in (TaskStatus.completed, TaskStatus.cancelled)
    ]
    targets += [
        {"kind": "event", "id": event.id, "title": event.title}
        for event in session.scalars(select(Event).where(Event.user_id == user.id))
        if event.sync_status != "deleted"
        and aware(event.start_at) < upper
        and aware(event.end_at) > lower
    ]
    return templates.TemplateResponse(
        request,
        "plan.html",
        {
            "page_title": "Daily plan",
            "active_nav": "plan",
            "day": day,
            "tomorrow": datetime.now(zone).date() + timedelta(days=1),
            "user": user,
            "proposals": proposals,
            "fingerprint": fingerprint(user.id, day, proposals),
            "working_start": user.working_hours_start or DEFAULT_START,
            "working_end": user.working_hours_end or DEFAULT_END,
            "error": error,
            "agenda": agenda,
            "thought": thought,
            "targets": targets,
            "timezone": user.timezone,
        },
        status_code=status_code,
    )


class PlanSubtask(BaseModel):
    title: str = Field(min_length=1, max_length=500)
    children: list["PlanSubtask"] = Field(default_factory=list, max_length=200)


class DayPlanItem(BaseModel):
    kind: Literal["task", "event", "reminder"]
    id: int | None = None
    title: str = Field(min_length=1, max_length=500)
    start: datetime
    end: datetime
    target_kind: Literal["task", "event"] | None = None
    target_id: int | None = None
    subtasks: list[PlanSubtask] = Field(default_factory=list, max_length=200)
    description: str | None = Field(default=None, max_length=200_000)
    channel: Literal["in_app", "browser", "telegram"] = "in_app"


class DayPlanInput(BaseModel):
    day: date
    items: list[DayPlanItem] = Field(min_length=1, max_length=200)


@router.post("/api/plan/apply")
def apply_day_plan(values: DayPlanInput, session: Session = Depends(get_session)):
    user = local_user(session)
    zone = ZoneInfo(user.timezone)
    service = TaskService(session, user.id)
    seen = set()
    subtask_count = 0

    def add_subtasks(parent: Task, children: list[PlanSubtask], depth: int = 1):
        nonlocal subtask_count
        if depth > 16:
            raise ValueError("Subtasks can be nested up to 16 levels")
        for child in children:
            subtask_count += 1
            if subtask_count > 200:
                raise ValueError("Add no more than 200 subtasks at once")
            task = service.create(
                child.title,
                parent_task_id=parent.id,
                status=TaskStatus.planned,
                commit=False,
            )
            if child.children:
                add_subtasks(task, child.children, depth + 1)

    try:
        # All changes share one transaction, including new items and reminders.
        for row in values.items:
            start = (
                row.start.replace(tzinfo=zone)
                if row.start.tzinfo is None
                else row.start
            )
            end = row.end.replace(tzinfo=zone) if row.end.tzinfo is None else row.end
            start, end = start.astimezone(UTC), end.astimezone(UTC)
            if start.astimezone(zone).date() != values.day or end <= start:
                raise ValueError(
                    "Each item needs a start on the selected day and a later end"
                )
            if not row.title.strip():
                raise ValueError("Each item needs a title")
            if row.subtasks and (row.kind != "task" or row.id is not None):
                raise ValueError("Subtasks can only be added with a new parent task")
            model = {"task": Task, "event": Event, "reminder": Reminder}[row.kind]
            item = None
            if row.id is not None:
                key = (row.kind, row.id)
                if key in seen:
                    raise ValueError("An item appears more than once")
                seen.add(key)
                item = session.scalar(
                    select(model).where(model.id == row.id, model.user_id == user.id)
                )
                if item is None:
                    raise ValueError("A planned item no longer exists")
            if row.kind == "task":
                fields = dict(title=row.title, scheduled_start=start, scheduled_end=end)
                if item:
                    if item.status in (TaskStatus.completed, TaskStatus.cancelled):
                        raise ValueError("A task is no longer active")
                    if item.status == TaskStatus.inbox:
                        fields["status"] = TaskStatus.planned
                    service.update(item.id, commit=False, **fields)
                else:
                    parent = service.create(
                        commit=False, status=TaskStatus.planned, **fields
                    )
                    add_subtasks(parent, row.subtasks)
            elif row.kind == "event":
                if item:
                    if (
                        item.external_provider
                        or item.sync_status == "deleted"
                        or item.all_day
                    ):
                        raise ValueError(
                            "Imported and all-day events cannot be rearranged here"
                        )
                    start_changed = aware(item.start_at) != start
                    item.title, item.start_at, item.end_at = (
                        row.title.strip(),
                        start,
                        end,
                    )
                    for reminder in session.scalars(
                        select(Reminder).where(
                            Reminder.event_id == item.id,
                            Reminder.user_id == user.id,
                            Reminder.relative_to == "start_at",
                            Reminder.status.in_(
                                (
                                    ReminderStatus.pending,
                                    ReminderStatus.due,
                                    ReminderStatus.snoozed,
                                )
                            ),
                        )
                    ):
                        if start_changed:
                            reminder.scheduled_at = start - timedelta(
                                minutes=reminder.offset_minutes or 0
                            )
                            reminder.snoozed_until = None
                else:
                    item = Event(
                        user_id=user.id,
                        title=row.title.strip(),
                        start_at=start,
                        end_at=end,
                        description=row.description or "",
                    )
                    session.add(item)
                    session.flush()
                session.add(
                    ActivityLog(
                        user_id=user.id, event_id=item.id, action="event_daily_planned"
                    )
                )
            elif item:
                if item.status in (
                    ReminderStatus.acknowledged,
                    ReminderStatus.cancelled,
                ):
                    raise ValueError("A reminder is no longer active")
                if aware(item.scheduled_at) != start:
                    item.scheduled_at = start
                    item.relative_to = item.offset_minutes = None
                    item.snoozed_until = item.claimed_at = item.next_attempt_at = None
                    item.status = ReminderStatus.pending
                item.title = row.title.strip()
                session.add(
                    ActivityLog(
                        user_id=user.id,
                        action="reminder_daily_planned",
                        details=str(item.id),
                    )
                )
            else:
                if bool(row.target_id) != bool(row.target_kind):
                    raise ValueError("Choose a valid reminder target")
                if row.target_id is None:
                    target = service.create(row.title, commit=False)
                    row.target_kind, row.target_id = "task", target.id
                ReminderService(session, user.id).create(
                    title=row.title,
                    scheduled_at=start,
                    channel=row.channel,
                    commit=False,
                    task_id=row.target_id if row.target_kind == "task" else None,
                    event_id=row.target_id if row.target_kind == "event" else None,
                )
        session.commit()
    except (ValueError, LookupError) as error:
        session.rollback()
        raise HTTPException(422, str(error)) from error
    return {"saved": len(values.items)}


@router.get("/plan")
def plan(request: Request, day: str = "", session: Session = Depends(get_session)):
    user = local_user(session)
    return plan_page(request, session, parse_day(day, user.timezone))


@router.post("/plan/hours")
def save_hours(
    request: Request,
    start: str = Form(...),
    end: str = Form(...),
    session: Session = Depends(get_session),
):
    user = local_user(session)
    try:
        first, last = time.fromisoformat(start), time.fromisoformat(end)
        if first >= last:
            raise ValueError
    except ValueError:
        return plan_page(
            request,
            session,
            parse_day("", user.timezone),
            error="Working hours must have a valid start before the end",
            status_code=422,
        )
    user.working_hours_start = first
    user.working_hours_end = last
    session.commit()
    return RedirectResponse("/plan", status_code=303)


@router.post("/plan/apply")
def apply_plan(
    request: Request,
    day: str = Form(...),
    plan_fingerprint: str = Form(...),
    selected: list[int] = Form(default=[]),
    session: Session = Depends(get_session),
):
    user = local_user(session)
    target = parse_day(day, user.timezone)
    proposals = propose_day(session, user, target)
    if plan_fingerprint != fingerprint(user.id, target, proposals):
        return plan_page(
            request,
            session,
            target,
            error="The proposed plan changed. Review it again before applying.",
            status_code=409,
        )
    by_id = {item.task_id: item for item in proposals}
    if not set(selected).issubset(by_id):
        raise HTTPException(400, "Unknown proposed task")
    service = TaskService(session, user.id)
    for task_id in dict.fromkeys(selected):
        item = by_id[task_id]
        service.update(
            task_id,
            commit=False,
            scheduled_start=item.start,
            scheduled_end=item.end,
            status=TaskStatus.planned,
        )
    session.commit()
    return RedirectResponse(f"/plan?day={target.isoformat()}", status_code=303)


@router.post("/tasks/{task_id}/plan-action")
def task_plan_action(
    task_id: int,
    action: str = Form(...),
    session: Session = Depends(get_session),
):
    user = local_user(session)
    task = TaskRepository(session, user.id).get(task_id)
    if task is None:
        raise HTTPException(404, "Task not found")
    if task.status in {TaskStatus.completed, TaskStatus.cancelled}:
        raise HTTPException(422, "Task is not active")
    if action == "keep_overdue":
        now = datetime.now(UTC)
        if not task.deadline or task.deadline.replace(tzinfo=UTC) >= now:
            raise HTTPException(422, "Task is not overdue")
        session.add(
            ActivityLog(
                user_id=user.id,
                task_id=task.id,
                action="task_kept_overdue",
                details="Kept deadline and current schedule",
            )
        )
        session.commit()
    else:
        try:
            slot = next_slot(session, user, task, action)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        if slot is None:
            raise HTTPException(422, "No free slot before the deadline")
        TaskService(session, user.id).update(
            task_id,
            scheduled_start=slot[0],
            scheduled_end=slot[1],
            status=TaskStatus.planned,
        )
    return RedirectResponse(f"/tasks/{task_id}", status_code=303)
