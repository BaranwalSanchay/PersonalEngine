"""Task recurrence setup and series management."""

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.db import get_session
from app.repositories import TaskRepository
from app.routes.web import local_time, local_user, parse_date, templates
from app.services.recurrence_service import WEEKDAYS, RecurrenceService

router = APIRouter()


def page(
    request: Request,
    session: Session,
    task_id: int,
    values: dict | None = None,
    error: str | None = None,
    status_code: int = 200,
):
    user = local_user(session)
    task = TaskRepository(session, user.id).get(task_id)
    if task is None:
        raise HTTPException(404, "Task not found")
    service = RecurrenceService(session, user.id)
    rule = service.get(task.recurrence_rule_id) if task.recurrence_rule_id else None
    instances = service.instances(rule.id) if rule else []
    initial = local_time(task.deadline or task.scheduled_start, user.timezone)
    return templates.TemplateResponse(
        request,
        "recurrence.html",
        {
            "page_title": "Repeat task",
            "active_nav": "tasks",
            "task": task,
            "rule": rule,
            "instances": instances,
            "timezone": user.timezone,
            "weekdays": WEEKDAYS,
            "values": values
            or {
                "kind": "daily",
                "anchor_kind": "deadline",
                "starts_at": initial,
                "interval": "2",
                "after_completion_days": "7",
                "weekdays": [],
            },
            "error": error,
        },
        status_code=status_code,
    )


@router.get("/tasks/{task_id}/recurrence")
def recurrence_page(
    task_id: int, request: Request, session: Session = Depends(get_session)
):
    return page(request, session, task_id)


@router.post("/tasks/{task_id}/recurrence")
async def create_recurrence(
    task_id: int, request: Request, session: Session = Depends(get_session)
):
    user = local_user(session)
    form = await request.form()
    values = dict(form)
    values["weekdays"] = form.getlist("weekdays")
    try:
        rule = RecurrenceService(session, user.id).create(
            task_id,
            kind=values.get("kind", ""),
            timezone=user.timezone,
            anchor_kind=values.get("anchor_kind", "deadline"),
            starts_at=parse_date(values.get("starts_at", ""), user.timezone),
            interval=int(values.get("interval") or 2),
            weekdays=values["weekdays"],
            after_completion_days=int(values.get("after_completion_days") or 7),
        )
    except LookupError as error:
        raise HTTPException(404, "Task not found") from error
    except (ValueError, TypeError) as error:
        session.rollback()
        return page(request, session, task_id, values, str(error), 422)
    return RedirectResponse(
        f"/tasks/{rule.template_task_id}/recurrence", status_code=303
    )


@router.post("/recurrence/{rule_id}/stop")
def stop_recurrence(rule_id: int, session: Session = Depends(get_session)):
    try:
        rule = RecurrenceService(session, local_user(session).id).deactivate(rule_id)
    except LookupError as error:
        raise HTTPException(404, "Recurrence not found") from error
    return RedirectResponse(
        f"/tasks/{rule.template_task_id}/recurrence", status_code=303
    )
