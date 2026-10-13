"""Manage reusable task lists and tags."""

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_session
from app.models import Tag, TaskList
from app.repositories import TagRepository, TaskListRepository
from app.routes.web import local_user, templates

router = APIRouter()


def valid_color(value: str) -> bool:
    return (
        len(value) == 7
        and value.startswith("#")
        and all(char in "0123456789abcdefABCDEF" for char in value[1:])
    )


@router.get("/tags")
def tags_page(request: Request, session: Session = Depends(get_session)):
    user = local_user(session)
    return templates.TemplateResponse(
        request,
        "tags.html",
        {
            "page_title": "Tags",
            "active_nav": "tags",
            "tags": TagRepository(session, user.id).list(),
            "error": None,
        },
    )


@router.post("/tags")
async def create_tag(request: Request, session: Session = Depends(get_session)):
    user = local_user(session)
    form = await request.form()
    name = str(form.get("name", "")).strip().lower()
    color = str(form.get("accent_color", "#455bd1"))
    if not name or len(name) > 100 or not valid_color(color):
        return templates.TemplateResponse(
            request,
            "tags.html",
            {
                "page_title": "Tags",
                "active_nav": "tags",
                "tags": TagRepository(session, user.id).list(),
                "error": "Enter a tag name (up to 100 characters) and a valid color.",
            },
            status_code=422,
        )
    if TagRepository(session, user.id).get_by_name(name):
        return templates.TemplateResponse(
            request,
            "tags.html",
            {
                "page_title": "Tags",
                "active_nav": "tags",
                "tags": TagRepository(session, user.id).list(),
                "error": "A tag with this name already exists.",
            },
            status_code=422,
        )
    tag = TagRepository(session, user.id).add(name)
    tag.accent_color = color
    session.commit()
    return RedirectResponse("/tags", status_code=303)


@router.post("/tags/{tag_id}")
async def update_tag(
    tag_id: int, request: Request, session: Session = Depends(get_session)
):
    user = local_user(session)
    tag = session.scalar(select(Tag).where(Tag.id == tag_id, Tag.user_id == user.id))
    if tag is None:
        raise HTTPException(404, "Tag not found")
    form = await request.form()
    name = str(form.get("name", "")).strip().lower()
    color = str(form.get("accent_color", ""))
    duplicate = TagRepository(session, user.id).get_by_name(name) if name else None
    if not name or len(name) > 100 or not valid_color(color):
        raise HTTPException(422, "Enter a tag name and a valid color")
    if duplicate is not None and duplicate.id != tag.id:
        raise HTTPException(422, "A tag with this name already exists")
    tag.name = name
    tag.accent_color = color
    session.commit()
    return RedirectResponse("/tags", status_code=303)


@router.post("/tags/{tag_id}/delete")
def delete_tag(tag_id: int, session: Session = Depends(get_session)):
    user = local_user(session)
    tag = session.scalar(select(Tag).where(Tag.id == tag_id, Tag.user_id == user.id))
    if tag is None:
        raise HTTPException(404, "Tag not found")
    session.delete(tag)
    session.commit()
    return RedirectResponse("/tags", status_code=303)


@router.get("/lists/new")
def new_task_list(request: Request):
    return templates.TemplateResponse(
        request,
        "task_list_form.html",
        {
            "page_title": "New list",
            "active_nav": "tasks",
            "list": None,
            "error": None,
        },
    )


@router.post("/lists")
async def create_task_list(request: Request, session: Session = Depends(get_session)):
    user = local_user(session)
    form = await request.form()
    name = str(form.get("name", "")).strip()
    color = str(form.get("accent_color", "#455bd1"))
    if not name or len(name) > 255 or not valid_color(color):
        return templates.TemplateResponse(
            request,
            "task_list_form.html",
            {
                "page_title": "New list",
                "active_nav": "tasks",
                "list": None,
                "error": "Enter a heading (up to 255 characters) and a valid color.",
            },
            status_code=422,
        )
    if session.scalar(
        select(TaskList).where(TaskList.user_id == user.id, TaskList.name == name)
    ):
        return templates.TemplateResponse(
            request,
            "task_list_form.html",
            {
                "page_title": "New list",
                "active_nav": "tasks",
                "list": None,
                "error": "A list with this heading already exists.",
            },
            status_code=422,
        )
    task_list = TaskListRepository(session, user.id).add(
        name, accent_color=color, pinned=form.get("pinned") == "on"
    )
    session.commit()
    return RedirectResponse(f"/lists/{task_list.id}", status_code=303)


@router.get("/lists/{list_id}")
def task_list_detail(
    list_id: int, request: Request, session: Session = Depends(get_session)
):
    user = local_user(session)
    task_list = TaskListRepository(session, user.id).get(list_id)
    if task_list is None:
        raise HTTPException(404, "List not found")
    return templates.TemplateResponse(
        request,
        "task_list_detail.html",
        {
            "page_title": task_list.name,
            "active_nav": "tasks",
            "list": task_list,
            "tasks": sorted(
                task_list.tasks, key=lambda task: (not task.pinned, task.id)
            ),
            "timezone": user.timezone,
        },
    )


@router.get("/lists/{list_id}/edit")
def edit_task_list(
    list_id: int, request: Request, session: Session = Depends(get_session)
):
    user = local_user(session)
    task_list = TaskListRepository(session, user.id).get(list_id)
    if task_list is None:
        raise HTTPException(404, "List not found")
    return templates.TemplateResponse(
        request,
        "task_list_form.html",
        {
            "page_title": "Edit list",
            "active_nav": "tasks",
            "list": task_list,
            "error": None,
        },
    )


@router.post("/lists/{list_id}")
async def update_task_list(
    list_id: int, request: Request, session: Session = Depends(get_session)
):
    user = local_user(session)
    task_list = TaskListRepository(session, user.id).get(list_id)
    if task_list is None:
        raise HTTPException(404, "List not found")
    form = await request.form()
    name = str(form.get("name", "")).strip()
    color = str(form.get("accent_color", ""))
    if not name or len(name) > 255 or not valid_color(color):
        raise HTTPException(422, "Enter a heading and a valid color")
    duplicate = session.scalar(
        select(TaskList).where(TaskList.user_id == user.id, TaskList.name == name)
    )
    if duplicate is not None and duplicate.id != task_list.id:
        raise HTTPException(422, "A list with this heading already exists")
    task_list.name = name
    task_list.accent_color = color
    task_list.pinned = form.get("pinned") == "on"
    session.commit()
    return RedirectResponse(f"/lists/{list_id}", status_code=303)


@router.post("/lists/{list_id}/delete")
def delete_task_list(list_id: int, session: Session = Depends(get_session)):
    user = local_user(session)
    task_list = TaskListRepository(session, user.id).get(list_id)
    if task_list is None:
        raise HTTPException(404, "List not found")
    for task in task_list.tasks:
        task.task_list_id = None
    session.delete(task_list)
    session.commit()
    return RedirectResponse("/tasks", status_code=303)


@router.post("/lists/{list_id}/pin")
def toggle_list_pin(list_id: int, session: Session = Depends(get_session)):
    user = local_user(session)
    task_list = TaskListRepository(session, user.id).get(list_id)
    if task_list is None:
        raise HTTPException(404, "List not found")
    task_list.pinned = not task_list.pinned
    session.commit()
    return RedirectResponse("/tasks", status_code=303)
