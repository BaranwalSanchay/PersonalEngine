"""Task search, grid edits, and bulk actions."""

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.db import get_session
from app.models import Priority, TaskStatus
from app.repositories import ProjectRepository, TaskRepository
from app.routes.web import local_user, optional_int, parse_date, templates
from app.services import TaskService
from app.services.search_service import SearchFilters, SearchService, parse_query

router = APIRouter()
COLUMNS = (
    "title",
    "status",
    "priority",
    "project",
    "deadline",
    "scheduled",
    "tags",
    "context",
    "estimate",
    "source",
    "recurring",
)
DEFAULT_COLUMNS = (
    "title",
    "status",
    "priority",
    "project",
    "deadline",
    "scheduled",
    "tags",
)
SORT_OPTIONS = (
    ("-created_at", "Newest first"),
    ("created_at", "Oldest first"),
    ("title", "Title A–Z"),
    ("-title", "Title Z–A"),
    ("deadline", "Deadline soonest"),
    ("-deadline", "Deadline latest"),
    ("scheduled", "Scheduled soonest"),
    ("priority", "Priority"),
)


def search_page(
    request: Request,
    session: Session,
    values: dict,
    tasks: list,
    columns: tuple[str, ...],
    error: str | None = None,
    status_code: int = 200,
    is_filtered: bool = False,
):
    user = local_user(session)
    return templates.TemplateResponse(
        request,
        "search.html",
        {
            "page_title": "Task grid",
            "active_nav": "search",
            "values": values,
            "tasks": tasks,
            "columns": columns,
            "all_columns": COLUMNS,
            "statuses": TaskStatus,
            "priorities": Priority,
            "projects": ProjectRepository(session, user.id).list(),
            "sort_options": SORT_OPTIONS,
            "timezone": user.timezone,
            "error": error,
            "is_filtered": is_filtered,
        },
        status_code=status_code,
    )


@router.get("/search")
@router.get("/tasks/grid")
def task_grid(request: Request, session: Session = Depends(get_session)):
    params = request.query_params
    values = {key: params.get(key, "") for key in SearchFilters.__dataclass_fields__}
    values["q"] = params.get("q", "")
    if not values["sort"]:
        values["sort"] = "-created_at"
    selected = params.getlist("columns")
    columns = tuple(column for column in COLUMNS if column in selected)
    if not selected:
        columns = DEFAULT_COLUMNS
    if "title" not in columns:
        columns = ("title", *columns)
    is_filtered = bool(
        values["q"]
        or any(
            values[key]
            for key in SearchFilters.__dataclass_fields__
            if key not in ("text", "sort")
        )
    )
    try:
        explicit = SearchFilters(
            **{key: values[key] for key in SearchFilters.__dataclass_fields__}
        )
        filters = parse_query(values["q"], explicit)
        user = local_user(session)
        tasks = SearchService(session, user.id, user.timezone).tasks(filters)
    except ValueError as error:
        return search_page(
            request,
            session,
            values,
            [],
            columns,
            str(error),
            status_code=422,
            is_filtered=is_filtered,
        )
    return search_page(
        request, session, values, tasks, columns, is_filtered=is_filtered
    )


@router.post("/tasks/{task_id}/inline")
async def inline_edit(
    task_id: int, request: Request, session: Session = Depends(get_session)
):
    user = local_user(session)
    if TaskRepository(session, user.id).get(task_id) is None:
        raise HTTPException(404, "Task not found")
    form = dict(await request.form())
    fields = {}
    try:
        for name in ("title", "status", "context"):
            if name in form:
                fields[name] = form[name]
        if "priority" in form:
            fields["manual_priority"] = form["priority"]
        if "project_id" in form:
            fields["project_id"] = optional_int(form["project_id"], "Project")
        if "deadline" in form:
            fields["deadline"] = parse_date(form["deadline"], user.timezone)
        TaskService(session, user.id).update(task_id, **fields)
    except (ValueError, TypeError) as error:
        raise HTTPException(422, str(error)) from error
    return RedirectResponse("/tasks/grid", status_code=303)


@router.post("/tasks/bulk")
async def bulk_edit(request: Request, session: Session = Depends(get_session)):
    user = local_user(session)
    form = await request.form()
    raw_ids = form.getlist("task_ids")
    if not raw_ids:
        raise HTTPException(422, "Select at least one task")
    if len(raw_ids) > 1000:
        raise HTTPException(422, "Select no more than 1000 tasks")
    try:
        ids = sorted({int(value) for value in raw_ids})
    except ValueError as error:
        raise HTTPException(422, "Invalid task selection") from error
    repo = TaskRepository(session, user.id)
    tasks = [repo.get(task_id) for task_id in ids]
    if any(task is None for task in tasks):
        raise HTTPException(404, "Task not found")
    action = form.get("action", "")
    service = TaskService(session, user.id)
    try:
        if action == "status":
            value = TaskStatus(form.get("status_value", ""))
            changes = [{"status": value} for _ in tasks]
        elif action == "project":
            project_id = optional_int(form.get("project_value", ""), "Project")
            service._validate_project(project_id)
            changes = [{"project_id": project_id} for _ in tasks]
        elif action == "tags":
            names = [name.strip() for name in form.get("tag_value", "").split(",")]
            if not any(names):
                raise ValueError("Enter one or more tags")
            changes = [
                {"tag_names": [*(tag.name for tag in task.tags), *names]}
                for task in tasks
            ]
        else:
            raise ValueError("Choose a bulk action")
        for task, change in zip(tasks, changes, strict=True):
            service.update(task.id, commit=False, **change)
        session.commit()
    except (ValueError, TypeError) as error:
        session.rollback()
        raise HTTPException(422, str(error)) from error
    return RedirectResponse("/tasks/grid", status_code=303)
