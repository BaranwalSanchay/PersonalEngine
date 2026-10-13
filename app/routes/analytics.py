"""Local analytics and weekly review pages."""

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.db import get_session
from app.routes.web import local_user, templates
from app.services.analytics_service import dashboard

router = APIRouter()


@router.get("/analytics")
def analytics_page(request: Request, session: Session = Depends(get_session)):
    user = local_user(session)
    return templates.TemplateResponse(
        request,
        "analytics.html",
        {
            "page_title": "Analytics",
            "active_nav": "analytics",
            "metrics": dashboard(session, user.id, user.timezone),
            "timezone": user.timezone,
        },
    )


@router.get("/review")
def weekly_review(request: Request, session: Session = Depends(get_session)):
    user = local_user(session)
    return templates.TemplateResponse(
        request,
        "weekly_review.html",
        {
            "page_title": "Weekly review",
            "active_nav": "analytics",
            "metrics": dashboard(session, user.id, user.timezone),
            "timezone": user.timezone,
        },
    )
