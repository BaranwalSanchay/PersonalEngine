"""Local iCalendar import and export pages."""

from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.db import get_session
from app.routes.web import local_user, templates
from app.services.ics_service import ImportResult, export_calendar, import_calendar

router = APIRouter()
MAX_ICS_BYTES = 5 * 1024 * 1024


def page(
    request: Request, result: ImportResult | None = None, error: str | None = None
):
    return templates.TemplateResponse(
        request,
        "ics.html",
        {
            "page_title": "Import and export calendar",
            "active_nav": "calendar",
            "result": result,
            "error": error,
        },
        status_code=422 if error else 200,
    )


@router.get("/calendar/ics")
def ics_page(request: Request):
    return page(request)


@router.post("/calendar/ics/import")
async def import_ics(
    request: Request,
    file: UploadFile = File(...),
    session: Session = Depends(get_session),
):
    user = local_user(session)
    filename = Path(file.filename or "").name
    if not filename.lower().endswith(".ics"):
        return page(request, error="Choose an .ics file")
    try:
        payload = await file.read(MAX_ICS_BYTES + 1)
    finally:
        await file.close()
    if len(payload) > MAX_ICS_BYTES:
        raise HTTPException(413, "ICS file exceeds 5 MB")
    try:
        result = import_calendar(session, user.id, payload, user.timezone, filename)
    except ValueError as error:
        session.rollback()
        return page(request, error=str(error))
    return page(request, result=result)


@router.get("/calendar/ics/export")
def export_ics(include_tasks: bool = False, session: Session = Depends(get_session)):
    user = local_user(session)
    payload = export_calendar(session, user.id, user.timezone, include_tasks)
    return Response(
        payload,
        media_type="text/calendar; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="personal-manager.ics"'},
    )
