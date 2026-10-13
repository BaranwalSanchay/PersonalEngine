"""Read-only Google Calendar OAuth and incremental event import."""

import json
from datetime import UTC, datetime, timedelta
from urllib.parse import quote
from zoneinfo import ZoneInfo

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import utc_now
from app.models import ActivityLog, Event, GoogleCalendar, IntegrationAccount
from app.services.ics_service import same_fields
from app.services.integration_crypto import credential_cipher

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
API_URL = "https://www.googleapis.com/calendar/v3"
SCOPE = "https://www.googleapis.com/auth/calendar.readonly"


def account_for(session: Session, user_id: int) -> IntegrationAccount | None:
    return session.scalar(
        select(IntegrationAccount).where(
            IntegrationAccount.user_id == user_id,
            IntegrationAccount.provider == "google",
        )
    )


def credentials(account: IntegrationAccount) -> dict:
    return json.loads(credential_cipher().decrypt(account.encrypted_token.encode()))


def save_credentials(account: IntegrationAccount, value: dict) -> None:
    account.encrypted_token = (
        credential_cipher().encrypt(json.dumps(value).encode()).decode()
    )


def request_json(method: str, url: str, **kwargs) -> dict:
    """One retry for transient server and quota failures."""
    import time

    for attempt in range(3):
        try:
            with httpx.Client(timeout=20) as client:
                response = client.request(method, url, **kwargs)
            if response.status_code in {429, 500, 502, 503, 504} and attempt < 2:
                time.sleep(2**attempt)
                continue
            response.raise_for_status()
            return response.json()
        except (httpx.TimeoutException, httpx.ConnectError):
            if attempt == 2:
                raise
            time.sleep(2**attempt)
    raise RuntimeError("Google request failed")


def exchange_code(code: str) -> dict:
    settings = get_settings()
    return request_json(
        "POST",
        TOKEN_URL,
        data={
            "code": code,
            "client_id": settings.google_client_id,
            "client_secret": settings.google_client_secret,
            "redirect_uri": settings.google_redirect_uri,
            "grant_type": "authorization_code",
        },
    )


def access_token(session: Session, account: IntegrationAccount) -> str:
    tokens = credentials(account)
    expiry = datetime.fromisoformat(tokens["expires_at"])
    if expiry > utc_now() + timedelta(minutes=2):
        return tokens["access_token"]
    settings = get_settings()
    refreshed = request_json(
        "POST",
        TOKEN_URL,
        data={
            "refresh_token": tokens["refresh_token"],
            "client_id": settings.google_client_id,
            "client_secret": settings.google_client_secret,
            "grant_type": "refresh_token",
        },
    )
    tokens["access_token"] = refreshed["access_token"]
    tokens["expires_at"] = (
        utc_now() + timedelta(seconds=refreshed["expires_in"])
    ).isoformat()
    save_credentials(account, tokens)
    return tokens["access_token"]


def google_get(
    session: Session, account: IntegrationAccount, path: str, params: dict | None = None
) -> dict:
    return request_json(
        "GET",
        f"{API_URL}/{path}",
        headers={"Authorization": f"Bearer {access_token(session, account)}"},
        params=params,
    )


def connect(session: Session, user_id: int, token_response: dict) -> IntegrationAccount:
    if "refresh_token" not in token_response:
        raise ValueError(
            "Google did not provide offline access; reconnect and grant consent"
        )
    if SCOPE not in token_response.get("scope", "").split():
        raise ValueError("Calendar read permission was not granted")
    token = token_response["access_token"]
    identity = request_json(
        "GET",
        "https://www.googleapis.com/oauth2/v3/userinfo",
        headers={"Authorization": f"Bearer {token}"},
    )
    external_id = identity["sub"]
    account = account_for(session, user_id)
    if account is None:
        account = IntegrationAccount(
            user_id=user_id, provider="google", external_user_id=external_id
        )
        session.add(account)
    else:
        if account.external_user_id != external_id:
            for calendar in session.scalars(
                select(GoogleCalendar).where(GoogleCalendar.account_id == account.id)
            ):
                session.delete(calendar)
        account.external_user_id = external_id
    account.display_name = identity.get("email") or external_id
    account.status = "connected"
    save_credentials(
        account,
        {
            "access_token": token,
            "refresh_token": token_response["refresh_token"],
            "expires_at": (
                utc_now() + timedelta(seconds=token_response["expires_in"])
            ).isoformat(),
        },
    )
    session.commit()
    return account


def list_calendars(
    session: Session, account: IntegrationAccount
) -> list[GoogleCalendar]:
    page = None
    while True:
        data = google_get(
            session,
            account,
            "users/me/calendarList",
            {"pageToken": page} if page else None,
        )
        for item in data.get("items", []):
            external_id = item.get("id", "")
            if not external_id or len(external_id) > 255:
                continue
            calendar = session.scalar(
                select(GoogleCalendar).where(
                    GoogleCalendar.account_id == account.id,
                    GoogleCalendar.external_id == external_id,
                )
            )
            if calendar is None:
                calendar = GoogleCalendar(
                    account_id=account.id, external_id=external_id, selected=False
                )
                session.add(calendar)
            calendar.name = (item.get("summary") or external_id)[:255]
        page = data.get("nextPageToken")
        if not page:
            break
    session.commit()
    return list(
        session.scalars(
            select(GoogleCalendar)
            .where(GoogleCalendar.account_id == account.id)
            .order_by(GoogleCalendar.name)
        )
    )


def event_fields(item: dict, calendar: GoogleCalendar, timezone: str) -> dict | None:
    start = item.get("start", {})
    end = item.get("end", {})
    all_day = "date" in start
    try:
        if all_day:
            zone = ZoneInfo(timezone)
            start_at = (
                datetime.fromisoformat(start["date"])
                .replace(tzinfo=zone)
                .astimezone(UTC)
            )
            end_at = (
                datetime.fromisoformat(end["date"]).replace(tzinfo=zone).astimezone(UTC)
            )
        else:
            start_at = datetime.fromisoformat(
                start["dateTime"].replace("Z", "+00:00")
            ).astimezone(UTC)
            end_at = datetime.fromisoformat(
                end["dateTime"].replace("Z", "+00:00")
            ).astimezone(UTC)
    except (KeyError, ValueError):
        return None
    if end_at <= start_at:
        return None
    return {
        "title": (item.get("summary") or "Untitled event")[:500],
        "description": item.get("description") or "",
        "start_at": start_at,
        "end_at": end_at,
        "all_day": all_day,
        "location": (item.get("location") or "")[:500] or None,
        "calendar_name": calendar.name,
        "sync_status": "synced",
    }


def sync_calendar(
    session: Session,
    account: IntegrationAccount,
    calendar: GoogleCalendar,
    timezone: str,
) -> dict:
    """Commit only after the last page provides a new cursor."""
    result = {"created": 0, "updated": 0, "deleted": 0, "skipped": 0}
    token = calendar.sync_token
    page = None
    seen: set[str] = set()
    try:
        while True:
            params = {"showDeleted": "true", "singleEvents": "true", "maxResults": 2500}
            if token:
                params["syncToken"] = token
            if page:
                params["pageToken"] = page
            try:
                data = google_get(
                    session,
                    account,
                    f"calendars/{quote(calendar.external_id, safe='')}/events",
                    params,
                )
            except httpx.HTTPStatusError as error:
                if error.response.status_code == 410 and token:
                    session.rollback()
                    calendar.sync_token = None
                    session.commit()
                    return sync_calendar(session, account, calendar, timezone)
                raise
            for item in data.get("items", []):
                event_id = item.get("id", "")
                if not event_id or len(event_id) + len(calendar.external_id) + 1 > 255:
                    result["skipped"] += 1
                    continue
                external_id = f"{calendar.external_id}:{event_id}"
                seen.add(external_id)
                event = session.scalar(
                    select(Event).where(
                        Event.user_id == account.user_id,
                        Event.external_provider == "google",
                        Event.external_id == external_id,
                    )
                )
                if item.get("status") == "cancelled":
                    if event:
                        event.sync_status = "deleted"
                        session.add(
                            ActivityLog(
                                user_id=account.user_id,
                                event_id=event.id,
                                action="google_event_deleted",
                                details=external_id,
                            )
                        )
                        result["deleted"] += 1
                    continue
                fields = event_fields(item, calendar, timezone)
                if fields is None:
                    result["skipped"] += 1
                    continue
                if event is None:
                    event = Event(
                        user_id=account.user_id,
                        external_provider="google",
                        external_id=external_id,
                        **fields,
                    )
                    session.add(event)
                    session.flush()
                    result["created"] += 1
                    action = "google_event_imported"
                elif not same_fields(event, fields):
                    for key, value in fields.items():
                        setattr(event, key, value)
                    result["updated"] += 1
                    action = "google_event_updated"
                else:
                    continue
                session.add(
                    ActivityLog(
                        user_id=account.user_id,
                        event_id=event.id,
                        action=action,
                        details=external_id,
                    )
                )
            page = data.get("nextPageToken")
            if not page:
                if token is None:
                    for old in session.scalars(
                        select(Event).where(
                            Event.user_id == account.user_id,
                            Event.external_provider == "google",
                            Event.sync_status != "deleted",
                        )
                    ):
                        if (old.external_id or "").startswith(
                            f"{calendar.external_id}:"
                        ) and old.external_id not in seen:
                            old.sync_status = "deleted"
                            session.add(
                                ActivityLog(
                                    user_id=account.user_id,
                                    event_id=old.id,
                                    action="google_event_deleted",
                                    details=old.external_id,
                                )
                            )
                            result["deleted"] += 1
                calendar.sync_token = data["nextSyncToken"]
                calendar.last_synced_at = utc_now()
                calendar.last_error = None
                account.last_synced_at = calendar.last_synced_at
                session.commit()
                return result
    except Exception as error:
        session.rollback()
        calendar.last_error = str(error)[:500]
        session.commit()
        raise
