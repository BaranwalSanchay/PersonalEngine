"""Optional Outlook Calendar connection and manual sync pages."""

import json
import secrets
import time

from cryptography.fernet import InvalidToken
from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_session
from app.models import Event, OutlookCalendar
from app.routes.web import local_user, templates
from app.services import outlook_calendar_service as outlook
from app.services.integration_crypto import credential_cipher

router = APIRouter(prefix="/calendar/outlook")


def enabled() -> None:
    settings = get_settings()
    if not settings.enable_microsoft_calendar:
        raise HTTPException(404, "Outlook Calendar is disabled")
    if not settings.ms_client_id or not settings.ms_client_secret:
        raise HTTPException(503, "Configure Microsoft OAuth credentials")
    if not settings.app_secret_key or settings.app_secret_key == "replace_me":
        raise HTTPException(503, "Configure APP_SECRET_KEY")


def page(request: Request, session: Session, message: str = "", error: str = ""):
    user = local_user(session)
    account = outlook.account_for(session, user.id)
    calendars = (
        list(
            session.scalars(
                select(OutlookCalendar)
                .where(OutlookCalendar.account_id == account.id)
                .order_by(OutlookCalendar.name)
            )
        )
        if account
        else []
    )
    return templates.TemplateResponse(
        request,
        "outlook_calendar.html",
        {
            "page_title": "Outlook Calendar",
            "active_nav": "calendar",
            "account": account,
            "calendars": calendars,
            "message": message,
            "error": error,
        },
    )


@router.get("")
def outlook_page(request: Request, session: Session = Depends(get_session)):
    enabled()
    return page(request, session)


@router.get("/connect")
def start_connect(session: Session = Depends(get_session)):
    enabled()
    user = local_user(session)
    settings = get_settings()
    flow = outlook.build_app().initiate_auth_code_flow(
        scopes=outlook.SCOPES,
        redirect_uri=settings.ms_redirect_uri,
    )
    if "auth_uri" not in flow or "state" not in flow:
        raise HTTPException(502, "Could not start Microsoft sign-in")
    cookie = (
        credential_cipher()
        .encrypt(
            json.dumps(
                {
                    "user_id": user.id,
                    "created": int(time.time()),
                    "flow": flow,
                }
            ).encode()
        )
        .decode()
    )
    response = RedirectResponse(flow["auth_uri"])
    response.set_cookie(
        "outlook_oauth_flow",
        cookie,
        max_age=600,
        httponly=True,
        samesite="lax",
        secure=settings.ms_redirect_uri.startswith("https://"),
    )
    return response


@router.get("/callback")
def callback(request: Request, session: Session = Depends(get_session)):
    enabled()
    user = local_user(session)
    cookie = request.cookies.get("outlook_oauth_flow", "")
    try:
        payload = json.loads(credential_cipher().decrypt(cookie.encode()))
        if (
            payload["user_id"] != user.id
            or not 0 <= time.time() - payload["created"] <= 600
        ):
            raise ValueError
        flow = payload["flow"]
        if not secrets.compare_digest(
            flow["state"], request.query_params.get("state", "")
        ):
            raise ValueError
    except (InvalidToken, ValueError, KeyError, TypeError) as exc:
        raise HTTPException(400, "Invalid or expired OAuth state") from exc
    if request.query_params.get("error"):
        return page(request, session, error="Microsoft authorization was cancelled")
    try:
        cache = outlook.token_cache()
        result = outlook.build_app(cache).acquire_token_by_auth_code_flow(
            flow, dict(request.query_params)
        )
        account = outlook.connect(session, user.id, result, cache)
        outlook.list_calendars(session, account)
    except (ValueError, KeyError) as exc:
        return page(request, session, error=str(exc))
    response = RedirectResponse("/calendar/outlook", status_code=303)
    response.delete_cookie("outlook_oauth_flow")
    return response


@router.post("/calendars")
def select_calendars(
    request: Request,
    selected: list[int] = Form(default=[]),
    session: Session = Depends(get_session),
):
    enabled()
    account = outlook.account_for(session, local_user(session).id)
    if account is None or account.status != "connected":
        raise HTTPException(404, "Connect Outlook first")
    calendars = list(
        session.scalars(
            select(OutlookCalendar).where(OutlookCalendar.account_id == account.id)
        )
    )
    if not set(selected).issubset({item.id for item in calendars}):
        raise HTTPException(400, "Unknown calendar")
    for calendar in calendars:
        calendar.selected = calendar.id in selected
    session.commit()
    return page(request, session, message="Calendar selection saved")


@router.post("/sync")
def sync(request: Request, session: Session = Depends(get_session)):
    enabled()
    user = local_user(session)
    account = outlook.account_for(session, user.id)
    if account is None or account.status != "connected":
        raise HTTPException(404, "Connect Outlook first")
    counts = {"created": 0, "updated": 0, "deleted": 0, "skipped": 0}
    failures = []
    calendars = list(
        session.scalars(
            select(OutlookCalendar).where(
                OutlookCalendar.account_id == account.id,
                OutlookCalendar.selected.is_(True),
            )
        )
    )
    for calendar in calendars:
        try:
            result = outlook.sync_calendar(session, account, calendar)
            for key in counts:
                counts[key] += result[key]
        except Exception:
            failures.append(calendar.name)
    message = (
        f"Sync complete: {counts['created']} added, {counts['updated']} updated, "
        f"{counts['deleted']} removed, {counts['skipped']} skipped"
    )
    return page(
        request,
        session,
        message=message,
        error=f"Could not sync: {', '.join(failures)}" if failures else "",
    )


@router.post("/disconnect")
def disconnect(session: Session = Depends(get_session)):
    enabled()
    account = outlook.account_for(session, local_user(session).id)
    if account:
        for calendar in session.scalars(
            select(OutlookCalendar).where(OutlookCalendar.account_id == account.id)
        ):
            session.delete(calendar)
        for event in session.scalars(
            select(Event).where(
                Event.user_id == account.user_id, Event.external_provider == "outlook"
            )
        ):
            event.sync_status = "deleted"
        account.encrypted_token = None
        account.status = "disconnected"
        session.commit()
    return RedirectResponse("/calendar/outlook", status_code=303)
