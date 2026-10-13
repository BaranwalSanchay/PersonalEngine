"""Optional Google Calendar connection and manual sync pages."""

import base64
import binascii
import hashlib
import hmac
import json
import secrets
import time
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_session
from app.models import Event, GoogleCalendar
from app.routes.web import local_user, templates
from app.services import google_calendar_service as google

router = APIRouter(prefix="/calendar/google")


def signed_state(user_id: int) -> str:
    payload = base64.urlsafe_b64encode(
        json.dumps(
            {
                "user_id": user_id,
                "nonce": secrets.token_urlsafe(24),
                "created": int(time.time()),
            }
        ).encode()
    ).decode()
    signature = hmac.new(
        get_settings().app_secret_key.encode(), payload.encode(), hashlib.sha256
    ).hexdigest()
    return f"{payload}.{signature}"


def state_user(state: str) -> int:
    try:
        payload, signature = state.rsplit(".", 1)
        expected = hmac.new(
            get_settings().app_secret_key.encode(), payload.encode(), hashlib.sha256
        ).hexdigest()
        if not hmac.compare_digest(signature, expected):
            raise ValueError
        decoded = json.loads(base64.urlsafe_b64decode(payload))
        if not 0 <= time.time() - decoded["created"] <= 600:
            raise ValueError
        return decoded["user_id"]
    except (ValueError, KeyError, TypeError, binascii.Error) as exc:
        raise HTTPException(400, "Invalid or expired OAuth state") from exc


def enabled() -> None:
    settings = get_settings()
    if not settings.enable_google_calendar:
        raise HTTPException(404, "Google Calendar is disabled")
    if not settings.google_client_id or not settings.google_client_secret:
        raise HTTPException(503, "Configure Google OAuth credentials")
    if not settings.app_secret_key or settings.app_secret_key == "replace_me":
        raise HTTPException(503, "Configure APP_SECRET_KEY")


def page(request: Request, session: Session, message: str = "", error: str = ""):
    user = local_user(session)
    account = google.account_for(session, user.id)
    calendars = (
        list(
            session.scalars(
                select(GoogleCalendar)
                .where(GoogleCalendar.account_id == account.id)
                .order_by(GoogleCalendar.name)
            )
        )
        if account
        else []
    )
    return templates.TemplateResponse(
        request,
        "google_calendar.html",
        {
            "page_title": "Google Calendar",
            "active_nav": "calendar",
            "account": account,
            "can_export": bool(
                account and account.encrypted_token and google.can_export(account)
            ),
            "calendars": calendars,
            "message": message,
            "error": error,
        },
    )


@router.get("")
def google_page(request: Request, session: Session = Depends(get_session)):
    enabled()
    return page(request, session)


@router.get("/connect")
def start_connect(session: Session = Depends(get_session)):
    enabled()
    user = local_user(session)
    state = signed_state(user.id)
    settings = get_settings()
    params = {
        "client_id": settings.google_client_id,
        "redirect_uri": settings.google_redirect_uri,
        "response_type": "code",
        "scope": f"{google.SCOPE} openid email",
        "access_type": "offline",
        "prompt": "consent",
        "state": state,
    }
    response = RedirectResponse(f"{google.AUTH_URL}?{urlencode(params)}")
    response.set_cookie(
        "google_oauth_state",
        state,
        max_age=600,
        httponly=True,
        samesite="lax",
        secure=settings.google_redirect_uri.startswith("https://"),
    )
    return response


@router.get("/callback")
def callback(
    request: Request,
    code: str = "",
    state: str = "",
    error: str = "",
    session: Session = Depends(get_session),
):
    enabled()
    user = local_user(session)
    if error:
        return page(request, session, error="Google authorization was cancelled")
    if (
        not code
        or not state
        or not secrets.compare_digest(
            state, request.cookies.get("google_oauth_state", "")
        )
    ):
        raise HTTPException(400, "Invalid OAuth state")
    if state_user(state) != user.id:
        raise HTTPException(400, "Invalid OAuth user")
    try:
        account = google.connect(session, user.id, google.exchange_code(code))
        google.list_calendars(session, account)
    except (ValueError, KeyError) as exc:
        return page(request, session, error=str(exc))
    response = RedirectResponse("/calendar/google", status_code=303)
    response.delete_cookie("google_oauth_state")
    return response


@router.post("/calendars")
def select_calendars(
    request: Request,
    selected: list[int] = Form(default=[]),
    session: Session = Depends(get_session),
):
    enabled()
    account = google.account_for(session, local_user(session).id)
    if account is None:
        raise HTTPException(404, "Connect Google first")
    calendars = list(
        session.scalars(
            select(GoogleCalendar).where(GoogleCalendar.account_id == account.id)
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
    account = google.account_for(session, user.id)
    if account is None:
        raise HTTPException(404, "Connect Google first")
    counts = {"created": 0, "updated": 0, "deleted": 0, "skipped": 0}
    failures = []
    for calendar in session.scalars(
        select(GoogleCalendar).where(
            GoogleCalendar.account_id == account.id, GoogleCalendar.selected.is_(True)
        )
    ):
        try:
            result = google.sync_calendar(session, account, calendar, user.timezone)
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


@router.post("/export-reminders")
def export_reminders(request: Request, session: Session = Depends(get_session)):
    enabled()
    account = google.account_for(session, local_user(session).id)
    if account is None or account.status != "connected":
        raise HTTPException(404, "Connect Google first")
    try:
        counts = google.export_reminders(session, account)
    except (ValueError, httpx.HTTPError) as exc:
        session.rollback()
        return page(request, session, error=f"Reminder export stopped: {exc}")
    return page(
        request,
        session,
        message=(
            f"Reminders exported: {counts['created']} added, "
            f"{counts['updated']} updated, {counts['removed']} removed, "
            f"{counts['unchanged']} unchanged."
        ),
    )


@router.post("/disconnect")
def disconnect(session: Session = Depends(get_session)):
    enabled()
    account = google.account_for(session, local_user(session).id)
    if account:
        for calendar in session.scalars(
            select(GoogleCalendar).where(GoogleCalendar.account_id == account.id)
        ):
            session.delete(calendar)
        for event in session.scalars(
            select(Event).where(
                Event.user_id == account.user_id, Event.external_provider == "google"
            )
        ):
            event.sync_status = "deleted"
        account.encrypted_token = None
        account.status = "disconnected"
        session.commit()
    return RedirectResponse("/calendar/google", status_code=303)
