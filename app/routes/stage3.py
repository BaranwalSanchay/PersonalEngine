"""Projects, Inbox triage, Today, and Upcoming pages."""

from datetime import UTC, date, datetime

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.db import get_session
from app.models import ActivityLog, Event, Project, Reminder, TaskStatus
from app.repositories import ProjectRepository, TaskRepository
from app.routes.web import local_user, parse_date, templates
from app.services import TaskService
from app.services.planning_views import today_sections, upcoming_groups
from app.services.priority_service import recommendations
from app.services.project_service import PROJECT_STATUSES, ProjectService

router = APIRouter()


def project_values(project: Project | None = None) -> dict:
    if project is None:
        return {
            "name": "",
            "description": "",
            "status": "active",
            "accent_color": "#455bd1",
            "start_date": "",
            "target_date": "",
        }
    return {
        "name": project.name,
        "description": project.description,
        "status": project.status,
        "accent_color": project.accent_color or "#455bd1",
        "start_date": project.start_date.isoformat() if project.start_date else "",
        "target_date": project.target_date.isoformat() if project.target_date else "",
    }


def project_fields(form: dict) -> dict:
    def parse_day(value: str) -> date | None:
        try:
            return date.fromisoformat(value) if value else None
        except ValueError as error:
            raise ValueError("Enter a valid project date") from error

    return {
        "name": form.get("name", ""),
        "description": form.get("description", ""),
        "status": form.get("status", "active"),
        "accent_color": form.get("accent_color", "#455bd1"),
        "start_date": parse_day(form.get("start_date", "")),
        "target_date": parse_day(form.get("target_date", "")),
    }


def project_form_page(
    request: Request,
    values: dict,
    project_id: int | None = None,
    error: str | None = None,
    status_code: int = 200,
):
    return templates.TemplateResponse(
        request,
        "project_form.html",
        {
            "page_title": "Edit project" if project_id else "New project",
            "active_nav": "projects",
            "values": values,
            "project_id": project_id,
            "statuses": PROJECT_STATUSES,
            "error": error,
        },
        status_code=status_code,
    )


@router.get("/projects")
def projects_page(request: Request, session: Session = Depends(get_session)):
    user = local_user(session)
    service = ProjectService(session, user.id)
    projects = service.projects.list()
    active = [
        (project, service.summary(project))
        for project in projects
        if not project.archived
    ]
    archived = [
        (project, service.summary(project)) for project in projects if project.archived
    ]
    return templates.TemplateResponse(
        request,
        "projects.html",
        {
            "page_title": "Projects",
            "active_nav": "projects",
            "active_projects": active,
            "archived_projects": archived,
            "timezone": user.timezone,
        },
    )


@router.get("/projects/new")
def new_project(request: Request):
    return project_form_page(request, project_values())


@router.post("/projects")
async def create_project(request: Request, session: Session = Depends(get_session)):
    user = local_user(session)
    form = dict(await request.form())
    try:
        project = ProjectService(session, user.id).create(**project_fields(form))
    except ValueError as error:
        return project_form_page(request, form, error=str(error), status_code=422)
    return RedirectResponse(f"/projects/{project.id}", status_code=303)


@router.get("/projects/{project_id}")
def project_detail(
    project_id: int, request: Request, session: Session = Depends(get_session)
):
    user = local_user(session)
    service = ProjectService(session, user.id)
    try:
        project = service.require(project_id)
    except LookupError as error:
        raise HTTPException(404, "Project not found") from error
    project_events = [
        event for event in project.events if event.sync_status != "deleted"
    ]
    task_ids = [task.id for task in project.tasks]
    event_ids = [event.id for event in project_events]
    reminder_conditions = []
    if task_ids:
        reminder_conditions.append(Reminder.task_id.in_(task_ids))
    if event_ids:
        reminder_conditions.append(Reminder.event_id.in_(event_ids))
    project_reminders = (
        list(
            session.scalars(
                select(Reminder)
                .where(Reminder.user_id == user.id, or_(*reminder_conditions))
                .order_by(Reminder.scheduled_at)
            )
        )
        if reminder_conditions
        else []
    )
    return templates.TemplateResponse(
        request,
        "project_detail.html",
        {
            "page_title": project.name,
            "active_nav": "projects",
            "project": project,
            "summary": service.summary(project),
            "events": sorted(project_events, key=lambda event: event.start_at),
            "project_reminders": project_reminders,
            "timezone": user.timezone,
        },
    )


@router.get("/projects/{project_id}/edit")
def edit_project(
    project_id: int, request: Request, session: Session = Depends(get_session)
):
    user = local_user(session)
    try:
        project = ProjectService(session, user.id).require(project_id)
    except LookupError as error:
        raise HTTPException(404, "Project not found") from error
    return project_form_page(request, project_values(project), project_id)


@router.post("/projects/{project_id}")
async def update_project(
    project_id: int, request: Request, session: Session = Depends(get_session)
):
    user = local_user(session)
    form = dict(await request.form())
    try:
        ProjectService(session, user.id).update(project_id, **project_fields(form))
    except LookupError as error:
        raise HTTPException(404, "Project not found") from error
    except ValueError as error:
        return project_form_page(request, form, project_id, str(error), 422)
    return RedirectResponse(f"/projects/{project_id}", status_code=303)


@router.post("/projects/{project_id}/notes")
async def save_project_notes(
    project_id: int, request: Request, session: Session = Depends(get_session)
):
    try:
        project = ProjectService(session, local_user(session).id).require(project_id)
    except LookupError as error:
        raise HTTPException(404, "Project not found") from error
    form = await request.form()
    notes = str(form.get("notes", ""))
    if len(notes) > 200_000:
        raise HTTPException(422, "Project notes are too long")
    project.notes = notes
    session.commit()
    return RedirectResponse(
        f"/projects/{project_id}?notes_saved=1#project-notes", status_code=303
    )


@router.post("/projects/{project_id}/{action}")
def project_action(
    project_id: int,
    action: str,
    request: Request,
    session: Session = Depends(get_session),
):
    service = ProjectService(session, local_user(session).id)
    try:
        if action == "archive":
            service.archive(project_id)
        elif action == "restore":
            service.archive(project_id, False)
        elif action == "delete":
            service.delete(project_id)
            return RedirectResponse("/projects", status_code=303)
        else:
            raise HTTPException(404, "Action not found")
    except LookupError as error:
        raise HTTPException(404, "Project not found") from error
    except ValueError as error:
        project = service.require(project_id)
        return templates.TemplateResponse(
            request,
            "project_detail.html",
            {
                "page_title": project.name,
                "active_nav": "projects",
                "project": project,
                "summary": service.summary(project),
                "events": [
                    event for event in project.events if event.sync_status != "deleted"
                ],
                "project_reminders": [],
                "timezone": local_user(session).timezone,
                "error": str(error),
            },
            status_code=422,
        )
    return RedirectResponse(f"/projects/{project_id}", status_code=303)


@router.get("/inbox")
def inbox_page(request: Request, session: Session = Depends(get_session)):
    user = local_user(session)
    tasks = [
        task
        for task in TaskRepository(session, user.id).list()
        if task.status == TaskStatus.inbox
    ]
    return templates.TemplateResponse(
        request,
        "inbox.html",
        {
            "page_title": "Inbox",
            "active_nav": "inbox",
            "tasks": tasks,
            "projects": ProjectRepository(session, user.id).list(),
            "timezone": user.timezone,
        },
    )


def inbox_task(session: Session, user_id: int, task_id: int):
    task = TaskRepository(session, user_id).get(task_id)
    if task is None or task.status != TaskStatus.inbox:
        raise HTTPException(404, "Inbox item not found")
    return task


@router.post("/inbox/{task_id}/organize")
async def organize_inbox(
    task_id: int, request: Request, session: Session = Depends(get_session)
):
    user = local_user(session)
    inbox_task(session, user.id, task_id)
    form = dict(await request.form())
    try:
        project_id = int(form["project_id"]) if form.get("project_id") else None
        TaskService(session, user.id).update(
            task_id,
            status=TaskStatus.planned,
            project_id=project_id,
            tag_names=form.get("tags", "").split(","),
            context=form.get("context", ""),
            deadline=parse_date(form.get("deadline", ""), user.timezone),
            scheduled_start=parse_date(form.get("scheduled_start", ""), user.timezone),
            scheduled_end=parse_date(form.get("scheduled_end", ""), user.timezone),
        )
    except (ValueError, TypeError) as error:
        return inbox_error(request, session, user, str(error))
    return RedirectResponse("/inbox", status_code=303)


def inbox_error(request: Request, session: Session, user, message: str):
    tasks = [
        task
        for task in TaskRepository(session, user.id).list()
        if task.status == TaskStatus.inbox
    ]
    return templates.TemplateResponse(
        request,
        "inbox.html",
        {
            "page_title": "Inbox",
            "active_nav": "inbox",
            "tasks": tasks,
            "projects": ProjectRepository(session, user.id).list(),
            "timezone": user.timezone,
            "error": message,
        },
        status_code=422,
    )


@router.post("/inbox/{task_id}/convert/{kind}")
async def convert_inbox(
    task_id: int,
    kind: str,
    request: Request,
    session: Session = Depends(get_session),
):
    user = local_user(session)
    task = inbox_task(session, user.id, task_id)
    form = dict(await request.form())
    service = TaskService(session, user.id)
    try:
        if kind == "task":
            service.update(task_id, status=TaskStatus.planned)
        elif kind == "reminder":
            when = parse_date(form.get("scheduled_at", ""), user.timezone)
            if when is None:
                raise ValueError("Choose a reminder time")
            reminder = Reminder(
                user_id=user.id,
                task_id=task_id,
                title=task.title,
                scheduled_at=when,
            )
            session.add(reminder)
            session.flush()
            session.add(
                ActivityLog(
                    user_id=user.id,
                    task_id=task_id,
                    action="reminder_created",
                    details=f"Reminder #{reminder.id} at {when.isoformat()}",
                )
            )
            service.update(task_id, status=TaskStatus.planned)
        elif kind == "event":
            start = parse_date(form.get("start_at", ""), user.timezone)
            end = parse_date(form.get("end_at", ""), user.timezone)
            if start is None or end is None or end <= start:
                raise ValueError("Choose an event start and end time")
            event = Event(
                user_id=user.id,
                title=task.title,
                description=task.description,
                start_at=start,
                end_at=end,
                calendar_name="Personal",
                project_id=task.project_id,
                accent_color=task.accent_color
                or (task.project.accent_color if task.project else None),
            )
            session.add(event)
            session.flush()
            session.add(
                ActivityLog(
                    user_id=user.id,
                    task_id=task_id,
                    event_id=event.id,
                    action="inbox_converted_to_event",
                )
            )
            service.cancel(task_id)
        elif kind == "archive":
            service.cancel(task_id)
        else:
            raise HTTPException(404, "Conversion not found")
    except (ValueError, TypeError) as error:
        session.rollback()
        return inbox_error(request, session, user, str(error))
    return RedirectResponse("/inbox", status_code=303)


@router.get("/today")
def today_page(request: Request, session: Session = Depends(get_session)):
    user = local_user(session)
    now = datetime.now(UTC)
    sections = today_sections(session, user.id, user.timezone, now)
    suggested = [
        item
        for item in recommendations(session, user.id, user.timezone, now)
        if item.actionable
    ][:5]
    return templates.TemplateResponse(
        request,
        "today.html",
        {
            "page_title": "Today",
            "active_nav": "today",
            "sections": sections,
            "recommendations": suggested,
            "timezone": user.timezone,
            "today": now,
        },
    )


@router.get("/upcoming")
def upcoming_page(request: Request, session: Session = Depends(get_session)):
    user = local_user(session)
    return templates.TemplateResponse(
        request,
        "upcoming.html",
        {
            "page_title": "Upcoming",
            "active_nav": "upcoming",
            "groups": upcoming_groups(session, user.id, user.timezone),
            "timezone": user.timezone,
        },
    )
