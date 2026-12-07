"""Server-rendered task pages."""

from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.db import get_session
from app.models import (
    ActivityLog,
    GoogleReminderExport,
    Priority,
    Reminder,
    ReminderDelivery,
    Task,
    TaskStatus,
    User,
)
from app.repositories import (
    ProjectRepository,
    TagRepository,
    TaskListRepository,
    TaskRepository,
)
from app.services import TaskService
from app.services.priority_service import recommendation_for

router = APIRouter()
templates = Jinja2Templates(
    directory=str(Path(__file__).resolve().parents[1] / "templates")
)


def local_user(session: Session) -> User:
    user = session.scalar(select(User).where(User.username == "local"))
    if user is None:
        raise HTTPException(
            503, "Local user is not initialized; run migrations and restart"
        )
    return user


def local_time(value: datetime | None, timezone: str) -> str:
    if value is None:
        return ""
    aware = value.replace(tzinfo=UTC) if value.tzinfo is None else value
    return aware.astimezone(ZoneInfo(timezone)).strftime("%Y-%m-%dT%H:%M")


templates.env.filters["local_time"] = local_time


class TaskCompletionInput(BaseModel):
    completed: bool


def task_form(
    task: object | None,
    timezone: str,
    parent_id: int | None = None,
    list_id: int | None = None,
    project_id: int | None = None,
) -> dict:
    if task is None:
        return {
            "title": "",
            "description": "",
            "status": "inbox",
            "priority": "medium",
            "deadline": "",
            "scheduled_start": "",
            "scheduled_end": "",
            "estimated_minutes": "",
            "actual_minutes": "",
            "context": "",
            "project_id": str(project_id or ""),
            "task_list_id": str(list_id or ""),
            "pinned": False,
            "accent_color": "",
            "selected_tag_ids": [],
            "parent_task_id": str(parent_id or ""),
        }
    return {
        "title": task.title,
        "description": task.description,
        "status": task.status.value,
        "priority": task.manual_priority.value,
        "deadline": local_time(task.deadline, timezone),
        "scheduled_start": local_time(task.scheduled_start, timezone),
        "scheduled_end": local_time(task.scheduled_end, timezone),
        "estimated_minutes": task.estimated_minutes
        if task.estimated_minutes is not None
        else "",
        "actual_minutes": task.actual_minutes
        if task.actual_minutes is not None
        else "",
        "context": task.context or "",
        "project_id": task.project_id or "",
        "task_list_id": task.task_list_id or "",
        "pinned": task.pinned,
        "accent_color": task.accent_color or "",
        "selected_tag_ids": [tag.id for tag in task.tags],
        "parent_task_id": task.parent_task_id or "",
    }


def parse_date(value: str, timezone: str) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError as error:
        raise ValueError("Enter a valid date and time") from error
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=ZoneInfo(timezone))
    return parsed.astimezone(UTC)


def optional_int(value: str, label: str) -> int | None:
    if not value:
        return None
    try:
        return int(value)
    except ValueError as error:
        raise ValueError(f"{label} must be a whole number") from error


def form_fields(form, timezone: str) -> dict:
    raw_ids = form.getlist("tag_ids") if hasattr(form, "getlist") else []
    if not raw_ids and form.get("tag_ids"):
        raw_ids = [form.get("tag_ids")]
    tag_ids = [optional_int(str(value), "Tag") for value in raw_ids]
    fields = {
        "title": form.get("title", ""),
        "description": form.get("description", ""),
        "status": TaskStatus(form.get("status", "inbox")),
        "manual_priority": Priority(form.get("priority", "medium")),
        "deadline": parse_date(form.get("deadline", ""), timezone),
        "scheduled_start": parse_date(form.get("scheduled_start", ""), timezone),
        "scheduled_end": parse_date(form.get("scheduled_end", ""), timezone),
        "estimated_minutes": optional_int(
            form.get("estimated_minutes", ""), "Estimate"
        ),
        "actual_minutes": optional_int(form.get("actual_minutes", ""), "Actual time"),
        "context": form.get("context", ""),
        "project_id": optional_int(form.get("project_id", ""), "Project"),
        "task_list_id": optional_int(form.get("task_list_id", ""), "List"),
        "pinned": form.get("pinned") in ("on", "true"),
        "accent_color": form.get("accent_color") or None,
    }
    if raw_ids or "tags" not in form:
        fields["tag_ids"] = tag_ids
    else:
        fields["tag_names"] = str(form.get("tags", "")).split(",")
    return fields


def form_page(
    request: Request,
    session: Session,
    user: User,
    values: dict,
    task_id: int | None = None,
    error: str | None = None,
    status_code: int = 200,
):
    projects = ProjectRepository(session, user.id).list()
    return templates.TemplateResponse(
        request,
        "task_form.html",
        {
            "page_title": "Edit task" if task_id else "New task",
            "active_nav": "tasks",
            "values": values,
            "task_id": task_id,
            "statuses": TaskStatus,
            "priorities": Priority,
            "projects": projects,
            "task_lists": TaskListRepository(session, user.id).list(),
            "tags": TagRepository(session, user.id).list(),
            "timezone": user.timezone,
            "error": error,
        },
        status_code=status_code,
    )


@router.get("/")
def home():
    return RedirectResponse("/today", status_code=303)


@router.get("/tasks")
def task_list(
    request: Request, status: str = "all", session: Session = Depends(get_session)
):
    user = local_user(session)
    tasks = TaskRepository(session, user.id).list()
    if status == "active":
        tasks = [
            task
            for task in tasks
            if task.status not in (TaskStatus.completed, TaskStatus.cancelled)
        ]
    elif status != "all":
        try:
            selected = TaskStatus(status)
        except ValueError as error:
            raise HTTPException(400, "Unknown status") from error
        tasks = [task for task in tasks if task.status == selected]
    tasks = sorted(
        tasks,
        key=lambda task: (
            task.status == TaskStatus.completed,
            not task.pinned,
            task.id,
        ),
    )
    task_lists = TaskListRepository(session, user.id).list()
    return templates.TemplateResponse(
        request,
        "tasks.html",
        {
            "page_title": "Tasks",
            "active_nav": "tasks",
            "tasks": tasks,
            "task_lists": task_lists,
            "selected_status": status,
            "timezone": user.timezone,
        },
    )


@router.get("/tasks/new")
def new_task(
    request: Request,
    parent_id: int | None = None,
    list_id: int | None = None,
    project_id: int | None = None,
    session: Session = Depends(get_session),
):
    user = local_user(session)
    if (
        parent_id is not None
        and TaskRepository(session, user.id).get(parent_id) is None
    ):
        raise HTTPException(404, "Parent task not found")
    if (
        list_id is not None
        and TaskListRepository(session, user.id).get(list_id) is None
    ):
        raise HTTPException(404, "List not found")
    if (
        project_id is not None
        and ProjectRepository(session, user.id).get(project_id) is None
    ):
        raise HTTPException(404, "Project not found")
    return form_page(
        request,
        session,
        user,
        task_form(None, user.timezone, parent_id, list_id, project_id),
    )


@router.post("/tasks")
async def create_task(request: Request, session: Session = Depends(get_session)):
    user = local_user(session)
    form = await request.form()
    try:
        fields = form_fields(form, user.timezone)
        parent_id = optional_int(form.get("parent_task_id", ""), "Parent task")
        priority = fields.pop("manual_priority")
        task = TaskService(session, user.id).create(
            priority=priority, parent_task_id=parent_id, **fields
        )
    except (ValueError, TypeError) as error:
        values = dict(form)
        values["selected_tag_ids"] = [
            int(value) for value in form.getlist("tag_ids") if value.isdigit()
        ]
        return form_page(
            request, session, user, values, error=str(error), status_code=422
        )
    return RedirectResponse(f"/tasks/{task.id}", status_code=303)


@router.get("/tasks/{task_id}")
def task_detail(
    task_id: int, request: Request, session: Session = Depends(get_session)
):
    user = local_user(session)
    repo = TaskRepository(session, user.id)
    task = repo.get(task_id)
    if task is None:
        raise HTTPException(404, "Task not found")
    history = list(
        session.scalars(
            select(ActivityLog)
            .where(ActivityLog.user_id == user.id, ActivityLog.task_id == task_id)
            .order_by(ActivityLog.created_at.desc(), ActivityLog.id.desc())
        )
    )
    return templates.TemplateResponse(
        request,
        "task_detail.html",
        {
            "page_title": task.title,
            "active_nav": "tasks",
            "task": task,
            "recommendation": recommendation_for(session, task, user.timezone),
            "subtasks": repo.children(task_id),
            "history": history,
            "timezone": user.timezone,
        },
    )


@router.get("/tasks/{task_id}/edit")
def edit_task(task_id: int, request: Request, session: Session = Depends(get_session)):
    user = local_user(session)
    task = TaskRepository(session, user.id).get(task_id)
    if task is None:
        raise HTTPException(404, "Task not found")
    return form_page(request, session, user, task_form(task, user.timezone), task_id)


@router.post("/tasks/{task_id}")
async def update_task(
    task_id: int, request: Request, session: Session = Depends(get_session)
):
    user = local_user(session)
    if TaskRepository(session, user.id).get(task_id) is None:
        raise HTTPException(404, "Task not found")
    form = await request.form()
    try:
        fields = form_fields(form, user.timezone)
        TaskService(session, user.id).update(task_id, **fields)
    except (ValueError, TypeError) as error:
        values = dict(form)
        values["selected_tag_ids"] = [
            int(value) for value in form.getlist("tag_ids") if value.isdigit()
        ]
        return form_page(request, session, user, values, task_id, str(error), 422)
    return RedirectResponse(f"/tasks/{task_id}", status_code=303)


@router.post("/tasks/{task_id}/delete-completed")
@router.post("/tasks/{task_id}/delete")
def delete_completed_task(
    task_id: int, request: Request, session: Session = Depends(get_session)
):
    user = local_user(session)
    task = TaskRepository(session, user.id).get(task_id)
    if task is None:
        raise HTTPException(404, "Task not found")
    if (
        request.url.path.endswith("/delete-completed")
        and task.status != TaskStatus.completed
    ):
        raise HTTPException(400, "Only completed tasks can be deleted here")
    list_id = task.task_list_id
    reminder_ids = select(Reminder.id).where(Reminder.task_id == task.id)
    session.execute(
        delete(GoogleReminderExport).where(
            GoogleReminderExport.reminder_id.in_(reminder_ids)
        )
    )
    session.execute(
        delete(ReminderDelivery).where(ReminderDelivery.reminder_id.in_(reminder_ids))
    )
    session.execute(delete(Reminder).where(Reminder.task_id == task.id))
    session.execute(
        update(ActivityLog).where(ActivityLog.task_id == task.id).values(task_id=None)
    )
    session.execute(
        update(Task).where(Task.parent_task_id == task.id).values(parent_task_id=None)
    )
    TaskRepository(session, user.id).delete(task)
    session.commit()
    target = (
        f"/lists/{list_id}"
        if list_id and request.headers.get("referer", "").endswith(f"/lists/{list_id}")
        else "/tasks"
    )
    return RedirectResponse(target, status_code=303)


@router.post("/tasks/{task_id}/{action}")
def task_action(task_id: int, action: str, session: Session = Depends(get_session)):
    service = TaskService(session, local_user(session).id)
    if action not in {"complete", "reopen", "cancel"}:
        raise HTTPException(404, "Action not found")
    try:
        getattr(service, action)(task_id)
    except LookupError as error:
        raise HTTPException(404, "Task not found") from error
    return RedirectResponse(f"/tasks/{task_id}", status_code=303)


@router.post("/api/tasks/{task_id}/completion")
def set_task_completion(
    task_id: int,
    values: TaskCompletionInput,
    session: Session = Depends(get_session),
):
    service = TaskService(session, local_user(session).id)
    try:
        task = (
            service.complete(task_id) if values.completed else service.reopen(task_id)
        )
    except LookupError as error:
        raise HTTPException(404, "Task not found") from error
    return {"id": task.id, "completed": task.status == TaskStatus.completed}


@router.post("/tasks/{task_id}/pin")
def toggle_task_pin(task_id: int, session: Session = Depends(get_session)):
    user = local_user(session)
    task = TaskRepository(session, user.id).get(task_id)
    if task is None:
        raise HTTPException(404, "Task not found")
    task.pinned = not task.pinned
    session.commit()
    return RedirectResponse("/tasks", status_code=303)
