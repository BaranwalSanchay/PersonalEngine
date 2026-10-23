"""Dated personal notes."""

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_session
from app.models import ThoughtPage
from app.routes.web import local_user, templates

router = APIRouter()


def page_date(value: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError as error:
        raise HTTPException(404, "Invalid diary date") from error


@router.get("/thoughtbox")
def today(request: Request, session: Session = Depends(get_session)):
    user = local_user(session)
    today_date = datetime.now(ZoneInfo(user.timezone)).date()
    return show_page(today_date.isoformat(), request, session)


@router.get("/thoughtbox/{entry_date}")
def show_page(
    entry_date: str, request: Request, session: Session = Depends(get_session)
):
    user = local_user(session)
    selected = page_date(entry_date)
    today_date = datetime.now(ZoneInfo(user.timezone)).date()
    page = session.scalar(
        select(ThoughtPage).where(
            ThoughtPage.user_id == user.id, ThoughtPage.entry_date == selected
        )
    )
    previous = session.scalars(
        select(ThoughtPage)
        .where(ThoughtPage.user_id == user.id, ThoughtPage.entry_date < selected)
        .order_by(ThoughtPage.entry_date.desc())
        .limit(30)
    ).all()
    recent = session.scalars(
        select(ThoughtPage)
        .where(ThoughtPage.user_id == user.id)
        .order_by(ThoughtPage.entry_date.desc())
        .limit(60)
    ).all()
    return templates.TemplateResponse(
        request,
        "thoughtbox.html",
        {
            "page_title": "ThoughtBox",
            "active_nav": "thoughtbox",
            "entry_date": selected,
            "today_date": today_date,
            "tomorrow_date": today_date + timedelta(days=1),
            "page": page,
            "previous": previous,
            "recent": recent,
        },
    )


@router.post("/thoughtbox/{entry_date}")
async def save_page(
    entry_date: str, request: Request, session: Session = Depends(get_session)
):
    user = local_user(session)
    selected = page_date(entry_date)
    form = await request.form()
    body = str(form.get("body", ""))
    if len(body) > 200_000:
        raise HTTPException(422, "Diary page is too long")
    page = session.scalar(
        select(ThoughtPage).where(
            ThoughtPage.user_id == user.id, ThoughtPage.entry_date == selected
        )
    )
    if page is None:
        page = ThoughtPage(user_id=user.id, entry_date=selected, body=body)
        session.add(page)
    else:
        page.body = body
    session.commit()
    return RedirectResponse(
        f"/thoughtbox/{selected.isoformat()}?saved=1", status_code=303
    )
