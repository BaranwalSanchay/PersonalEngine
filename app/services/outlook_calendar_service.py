"""Read-only Microsoft Graph calendar import with MSAL token caching."""

import time
from datetime import UTC, datetime, timedelta
from urllib.parse import quote, urlparse
from zoneinfo import ZoneInfo

import httpx
import msal
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import utc_now
from app.models import ActivityLog, Event, IntegrationAccount, OutlookCalendar
from app.services.ics_service import same_fields
from app.services.integration_crypto import credential_cipher

GRAPH_ROOT = "https://graph.microsoft.com/v1.0"
SCOPES = ["Calendars.Read", "User.Read"]


def account_for(session: Session, user_id: int) -> IntegrationAccount | None:
    return session.scalar(
        select(IntegrationAccount).where(
            IntegrationAccount.user_id == user_id,
            IntegrationAccount.provider == "outlook",
        )
    )


def token_cache(
    account: IntegrationAccount | None = None,
) -> msal.SerializableTokenCache:
    cache = msal.SerializableTokenCache()
    if account and account.encrypted_token:
        cache.deserialize(
            credential_cipher().decrypt(account.encrypted_token.encode()).decode()
        )
    return cache


def store_cache(
    account: IntegrationAccount, cache: msal.SerializableTokenCache
) -> None:
    account.encrypted_token = (
        credential_cipher().encrypt(cache.serialize().encode()).decode()
    )


def build_app(cache: msal.SerializableTokenCache | None = None):
    settings = get_settings()
    return msal.ConfidentialClientApplication(
        settings.ms_client_id,
        authority=f"https://login.microsoftonline.com/{settings.ms_tenant_id}",
        client_credential=settings.ms_client_secret,
        token_cache=cache,
    )


def graph_request(url: str, token: str, params: dict | None = None) -> dict:
    parsed = urlparse(url)
    if (
        parsed.scheme != "https"
        or parsed.netloc != "graph.microsoft.com"
        or not parsed.path.startswith("/v1.0/")
    ):
        raise ValueError("Invalid Microsoft Graph continuation URL")
    for attempt in range(3):
        try:
            with httpx.Client(timeout=20) as client:
                response = client.get(
                    url,
                    params=params,
                    headers={
                        "Authorization": f"Bearer {token}",
                        "Prefer": 'outlook.timezone="UTC", IdType="ImmutableId"',
                    },
                )
            if response.status_code in {429, 500, 502, 503, 504} and attempt < 2:
                time.sleep(2**attempt)
                continue
            response.raise_for_status()
            return response.json()
        except (httpx.TimeoutException, httpx.ConnectError):
            if attempt == 2:
                raise
            time.sleep(2**attempt)
    raise RuntimeError("Microsoft Graph request failed")


def connect(
    session: Session,
    user_id: int,
    result: dict,
    cache: msal.SerializableTokenCache,
) -> IntegrationAccount:
    if "access_token" not in result:
        raise ValueError(result.get("error_description") or "Microsoft sign-in failed")
    identity = graph_request(f"{GRAPH_ROOT}/me", result["access_token"])
    external_id = identity["id"]
    account = account_for(session, user_id)
    if account is None:
        account = IntegrationAccount(
            user_id=user_id, provider="outlook", external_user_id=external_id
        )
        session.add(account)
    else:
        if account.external_user_id != external_id:
            for calendar in session.scalars(
                select(OutlookCalendar).where(OutlookCalendar.account_id == account.id)
            ):
                session.delete(calendar)
            for event in session.scalars(
                select(Event).where(
                    Event.user_id == user_id, Event.external_provider == "outlook"
                )
            ):
                event.sync_status = "deleted"
        account.external_user_id = external_id
    account.display_name = (
        identity.get("mail") or identity.get("userPrincipalName") or external_id
    )
    account.status = "connected"
    store_cache(account, cache)
    session.commit()
    return account


def access_token(session: Session, account: IntegrationAccount) -> str:
    if account.status != "connected" or not account.encrypted_token:
        raise ValueError("Connect Outlook Calendar first")
    cache = token_cache(account)
    app = build_app(cache)
    accounts = app.get_accounts()
    if not accounts:
        raise ValueError("Microsoft sign-in expired; reconnect")
    result = app.acquire_token_silent(SCOPES, account=accounts[0])
    if not result or "access_token" not in result:
        raise ValueError("Microsoft sign-in expired; reconnect")
    if cache.has_state_changed:
        store_cache(account, cache)
    return result["access_token"]


def graph_get(
    session: Session, account: IntegrationAccount, url: str, params: dict | None = None
) -> dict:
    return graph_request(url, access_token(session, account), params)


def list_calendars(
    session: Session, account: IntegrationAccount
) -> list[OutlookCalendar]:
    url = f"{GRAPH_ROOT}/me/calendars"
    while url:
        data = graph_get(session, account, url)
        for item in data.get("value", []):
            external_id = item.get("id", "")
            if not external_id or len(external_id) > 255:
                continue
            calendar = session.scalar(
                select(OutlookCalendar).where(
                    OutlookCalendar.account_id == account.id,
                    OutlookCalendar.external_id == external_id,
                )
            )
            if calendar is None:
                calendar = OutlookCalendar(
                    account_id=account.id, external_id=external_id, selected=False
                )
                session.add(calendar)
            calendar.name = (item.get("name") or external_id)[:255]
            calendar.is_default = bool(item.get("isDefaultCalendar"))
        url = data.get("@odata.nextLink")
    session.commit()
    return list(
        session.scalars(
            select(OutlookCalendar)
            .where(OutlookCalendar.account_id == account.id)
            .order_by(OutlookCalendar.name)
        )
    )


def graph_datetime(value: dict) -> datetime:
    parsed = datetime.fromisoformat(value["dateTime"].replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        graph_zone = value.get("timeZone") or "UTC"
        try:
            parsed = parsed.replace(tzinfo=ZoneInfo(graph_zone))
        except KeyError:
            if graph_zone != "UTC":
                raise ValueError(f"Unsupported Graph time zone: {graph_zone}") from None
            parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def event_fields(item: dict, calendar: OutlookCalendar) -> dict | None:
    try:
        start = graph_datetime(item["start"])
        end = graph_datetime(item["end"])
    except (KeyError, ValueError, TypeError):
        return None
    if end <= start:
        return None
    location = item.get("location") or {}
    body = item.get("body") or {}
    return {
        "title": (item.get("subject") or "Untitled event")[:500],
        "description": body.get("content") or "",
        "start_at": start,
        "end_at": end,
        "all_day": bool(item.get("isAllDay")),
        "location": (location.get("displayName") or "")[:500] or None,
        "calendar_name": calendar.name,
        "external_calendar_id": calendar.external_id,
        "sync_status": "synced",
    }


def sync_calendar(
    session: Session, account: IntegrationAccount, calendar: OutlookCalendar
) -> dict:
    """Apply a complete Graph page chain as one database transaction."""
    now = utc_now()
    start = calendar.window_start or now - timedelta(days=365)
    end = calendar.window_end or now + timedelta(days=730)
    if calendar.window_end and calendar.window_end.replace(
        tzinfo=UTC
    ) < now + timedelta(days=90):
        start, end = now - timedelta(days=365), now + timedelta(days=730)
        calendar.delta_link = None
    full = not (calendar.is_default and calendar.delta_link)
    if calendar.is_default:
        url = calendar.delta_link or f"{GRAPH_ROOT}/me/calendarView/delta"
    else:
        url = (
            f"{GRAPH_ROOT}/me/calendars/"
            f"{quote(calendar.external_id, safe='')}/calendarView"
        )
    params = (
        None
        if calendar.delta_link and calendar.is_default
        else {"startDateTime": start.isoformat(), "endDateTime": end.isoformat()}
    )
    result = {"created": 0, "updated": 0, "deleted": 0, "skipped": 0}
    seen = set()
    try:
        while url:
            try:
                data = graph_get(session, account, url, params)
            except httpx.HTTPStatusError as error:
                if error.response.status_code in {404, 410} and calendar.delta_link:
                    session.rollback()
                    calendar.delta_link = None
                    session.commit()
                    return sync_calendar(session, account, calendar)
                raise
            for item in data.get("value", []):
                external_id = item.get("id", "")
                if not external_id or len(external_id) > 255:
                    result["skipped"] += 1
                    continue
                seen.add(external_id)
                event = session.scalar(
                    select(Event).where(
                        Event.user_id == account.user_id,
                        Event.external_provider == "outlook",
                        Event.external_id == external_id,
                    )
                )
                if "@removed" in item:
                    if (
                        event
                        and event.external_calendar_id == calendar.external_id
                        and event.sync_status != "deleted"
                    ):
                        event.sync_status = "deleted"
                        session.add(
                            ActivityLog(
                                user_id=account.user_id,
                                event_id=event.id,
                                action="outlook_event_deleted",
                                details=external_id,
                            )
                        )
                        result["deleted"] += 1
                    continue
                fields = event_fields(item, calendar)
                if fields is None:
                    result["skipped"] += 1
                    continue
                if event is None:
                    event = Event(
                        user_id=account.user_id,
                        external_provider="outlook",
                        external_id=external_id,
                        **fields,
                    )
                    session.add(event)
                    session.flush()
                    action = "outlook_event_imported"
                    result["created"] += 1
                elif not same_fields(event, fields):
                    for key, value in fields.items():
                        setattr(event, key, value)
                    action = "outlook_event_updated"
                    result["updated"] += 1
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
            url = data.get("@odata.nextLink")
            params = None
            if not url:
                if calendar.is_default and not data.get("@odata.deltaLink"):
                    raise ValueError("Microsoft Graph did not return a delta cursor")
                if full:
                    for old in session.scalars(
                        select(Event).where(
                            Event.user_id == account.user_id,
                            Event.external_provider == "outlook",
                            Event.external_calendar_id == calendar.external_id,
                            Event.sync_status != "deleted",
                        )
                    ):
                        if old.external_id not in seen:
                            old.sync_status = "deleted"
                            session.add(
                                ActivityLog(
                                    user_id=account.user_id,
                                    event_id=old.id,
                                    action="outlook_event_deleted",
                                    details=old.external_id,
                                )
                            )
                            result["deleted"] += 1
                calendar.delta_link = (
                    data.get("@odata.deltaLink") if calendar.is_default else None
                )
                calendar.window_start = start
                calendar.window_end = end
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
