"""Local archive export and import UI."""

import json

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from fastapi.responses import RedirectResponse, Response
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.db import get_session
from app.routes.web import local_user, templates
from app.services.archive_service import (
    MAX_ARCHIVE_BYTES,
    export_archive,
    import_archive,
)

router = APIRouter()


@router.get("/data")
def data_page(request: Request, session: Session = Depends(get_session)):
    local_user(session)
    return templates.TemplateResponse(
        request,
        "data.html",
        {
            "page_title": "Your data",
            "active_nav": "data",
            "imported": request.query_params.get("imported") == "1",
        },
    )


@router.get("/data/export")
def data_export(session: Session = Depends(get_session)):
    local_user(session)
    try:
        payload = json.dumps(export_archive(session), ensure_ascii=False).encode(
            "utf-8"
        )
    except ValueError as error:
        raise HTTPException(409, str(error)) from error
    return Response(
        payload,
        media_type="application/json",
        headers={
            "Content-Disposition": 'attachment; filename="personal-manager-data.json"',
            "Cache-Control": "no-store",
        },
    )


@router.post("/data/import")
async def data_import(
    archive: UploadFile = File(...), session: Session = Depends(get_session)
):
    local_user(session)
    try:
        data = await archive.read(MAX_ARCHIVE_BYTES + 1)
        if len(data) > MAX_ARCHIVE_BYTES:
            raise HTTPException(413, "Archive exceeds 25 MB")
        try:
            payload = json.loads(data)
            counts = import_archive(session, payload)
        except (ValueError, TypeError, KeyError, SQLAlchemyError) as error:
            raise HTTPException(422, str(error)) from error
    finally:
        await archive.close()
    return RedirectResponse(
        f"/data?imported=1&tasks={counts['tasks']}", status_code=303
    )
