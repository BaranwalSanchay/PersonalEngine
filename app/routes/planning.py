"""Reviewable daily plans and explicit task scheduling actions."""

from datetime import UTC, date, datetime, time
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.db import get_session
from app.models import ActivityLog, TaskStatus
from app.repositories import TaskRepository
from app.routes.web import local_user, templates
from app.services import TaskService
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
    return templates.TemplateResponse(
        request,
        "plan.html",
        {
            "page_title": "Daily plan",
            "active_nav": "plan",
            "day": day,
            "user": user,
            "proposals": proposals,
            "fingerprint": fingerprint(user.id, day, proposals),
            "working_start": user.working_hours_start or DEFAULT_START,
            "working_end": user.working_hours_end or DEFAULT_END,
            "error": error,
        },
        status_code=status_code,
    )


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
