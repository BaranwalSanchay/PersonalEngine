"""Google Calendar OAuth, event import, and reminder export."""

import hashlib
import json
from datetime import UTC, datetime, timedelta
from urllib.parse import quote
from zoneinfo import ZoneInfo

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import utc_now
from app.models import (
    ActivityLog,
    Event,
    GoogleCalendar,
    GoogleReminderExport,
    IntegrationAccount,
    Reminder,
    ReminderStatus,
)
from app.services.ics_service import same_fields
from app.services.integration_crypto import credential_cipher

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
API_URL = "https://www.googleapis.com/calendar/v3"
READ_SCOPE = "https://www.googleapis.com/auth/calendar.readonly"
WRITE_SCOPE = "https://www.googleapis.com/auth/calendar.events"
SCOPE = f"{READ_SCOPE} {WRITE_SCOPE}"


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
            return response.json() if response.content else {}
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
    granted = set(token_response.get("scope", "").split())
    if not {READ_SCOPE, WRITE_SCOPE}.issubset(granted):
        raise ValueError("Calendar read and event permissions were not granted")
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
            "scope": token_response["scope"],
        },
    )
    session.commit()
    return account


def can_export(account: IntegrationAccount) -> bool:
    return WRITE_SCOPE in credentials(account).get("scope", "").split()


def reminder_payload(reminder: Reminder, when: datetime) -> dict:
    start = when.isoformat()
    return {
        "summary": reminder.title,
        "description": "Exported from Engine reminder",
        "start": {"dateTime": start},
        "end": {"dateTime": (when + timedelta(minutes=5)).isoformat()},
        "transparency": "transparent",
        "reminders": {
            "useDefault": False,
            "overrides": [{"method": "popup", "minutes": 0}],
        },
        "extendedProperties": {"private": {"engineReminderId": str(reminder.id)}},
    }


def export_reminders(session: Session, account: IntegrationAccount) -> dict[str, int]:
    """Reconcile local reminders with popup events on the primary calendar."""
    if not can_export(account):
        raise ValueError("Reconnect Google to grant calendar event access")
    result = {"created": 0, "updated": 0, "removed": 0, "unchanged": 0}
    now = utc_now()
    token = access_token(session, account)
    headers = {"Authorization": f"Bearer {token}"}
    calendar_path = f"{API_URL}/calendars/primary/events"
    exports = {
        item.reminder_id: item
        for item in session.scalars(
            select(GoogleReminderExport).where(
                GoogleReminderExport.account_id == account.id
            )
        )
    }
    for reminder in session.scalars(
        select(Reminder).where(Reminder.user_id == account.user_id)
    ):
        mapping = exports.get(reminder.id)
        when = (
            reminder.snoozed_until
            if reminder.status == ReminderStatus.snoozed
            else reminder.scheduled_at
        )
        if when and when.tzinfo is None:
            when = when.replace(tzinfo=UTC)
        active = (
            reminder.status in {ReminderStatus.pending, ReminderStatus.snoozed}
            and when
            and when > now
        )
        if not active:
            if mapping and mapping.calendar_id == "primary":
                try:
                    request_json(
                        "DELETE", f"{calendar_path}/{mapping.event_id}", headers=headers
                    )
                except httpx.HTTPStatusError as error:
                    if error.response.status_code not in {404, 410}:
                        raise
                session.delete(mapping)
                session.commit()
                result["removed"] += 1
            continue
        payload = reminder_payload(reminder, when)
        digest = hashlib.sha256(
            json.dumps(payload, sort_keys=True).encode()
        ).hexdigest()
        if mapping and mapping.payload_hash == digest:
            result["unchanged"] += 1
            continue
        event_id = (
            mapping.event_id
            if mapping
            else "engine"
            + hashlib.sha256(
                f"{get_settings().app_secret_key}:{account.external_user_id}:{reminder.id}".encode()
            ).hexdigest()[:32]
        )
        payload["id"] = event_id
        try:
            if mapping:
                request_json(
                    "PUT", f"{calendar_path}/{event_id}", headers=headers, json=payload
                )
            else:
                request_json("POST", calendar_path, headers=headers, json=payload)
        except httpx.HTTPStatusError as error:
            if not mapping and error.response.status_code == 409:
                request_json(
                    "PUT", f"{calendar_path}/{event_id}", headers=headers, json=payload
                )
            elif mapping and error.response.status_code in {404, 410}:
                request_json("POST", calendar_path, headers=headers, json=payload)
            else:
                raise
        if mapping:
            mapping.payload_hash = digest
            result["updated"] += 1
        else:
            session.add(
                GoogleReminderExport(
                    reminder_id=reminder.id,
                    account_id=account.id,
                    calendar_id="primary",
                    event_id=event_id,
                    payload_hash=digest,
                )
            )
            result["created"] += 1
        session.commit()
    return result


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
                if (
                    item.get("extendedProperties", {})
                    .get("private", {})
                    .get("engineReminderId")
                ):
                    continue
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
