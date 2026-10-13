"""Google integration without live network calls."""

from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_engine
from app.main import app
from app.models import (
    Event,
    GoogleCalendar,
    GoogleReminderExport,
    IntegrationAccount,
    Reminder,
    ReminderStatus,
    Task,
)
from app.services import google_calendar_service as google


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv(
        "DATABASE_URL", f"sqlite:///{(tmp_path / 'google.db').as_posix()}"
    )
    monkeypatch.setenv("ENABLE_REMINDER_SCHEDULER", "false")
    monkeypatch.setenv("ENABLE_RECURRENCE_SCHEDULER", "false")
    monkeypatch.setenv("ENABLE_GOOGLE_CALENDAR", "true")
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "mock-client")
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "mock-secret")
    monkeypatch.setenv("APP_SECRET_KEY", "test-only-encryption-key")
    get_settings.cache_clear()
    get_engine.cache_clear()
    command.upgrade(Config("alembic.ini"), "head")
    with TestClient(app) as test_client:
        yield test_client
    get_engine().dispose()
    get_engine.cache_clear()
    get_settings.cache_clear()


def test_google_connect_sync_update_delete_and_disconnect(client, monkeypatch):
    def fake_request(method, url, **kwargs):
        if url == google.TOKEN_URL:
            return {
                "access_token": "access",
                "refresh_token": "refresh",
                "expires_in": 3600,
                "scope": f"{google.SCOPE} openid email",
            }
        return {"sub": "google-user", "email": "person@example.test"}

    monkeypatch.setattr(google, "request_json", fake_request)
    monkeypatch.setattr(
        google,
        "google_get",
        lambda _s, _a, _p, _params=None: {
            "items": [{"id": "calendar-1", "summary": "Work"}]
        },
    )
    start = client.get("/calendar/google/connect", follow_redirects=False)
    assert start.status_code == 307
    params = parse_qs(urlparse(start.headers["location"]).query)
    assert params["redirect_uri"] == [
        "http://127.0.0.1:8000/calendar/google/callback"
    ]
    state = params["state"][0]
    assert client.get("/calendar/google/callback?code=ok&state=bad").status_code == 400
    callback = client.get(f"/calendar/google/callback?code=ok&state={state}")
    assert callback.status_code == 200
    with Session(get_engine()) as session:
        account = session.scalar(select(IntegrationAccount))
        calendar = session.scalar(select(GoogleCalendar))
        assert account.encrypted_token and "refresh" not in account.encrypted_token
        calendar_id = calendar.id
    assert (
        client.post(
            "/calendar/google/calendars", data={"selected": calendar_id}
        ).status_code
        == 200
    )

    versions = [
        {
            "items": [
                {
                    "id": "event-1",
                    "summary": "Meeting",
                    "start": {"dateTime": "2026-10-09T10:00:00Z"},
                    "end": {"dateTime": "2026-10-09T11:00:00Z"},
                }
            ],
            "nextSyncToken": "cursor-1",
        },
        {
            "items": [
                {
                    "id": "event-1",
                    "summary": "Review",
                    "start": {"dateTime": "2026-10-09T10:00:00Z"},
                    "end": {"dateTime": "2026-10-09T11:00:00Z"},
                }
            ],
            "nextSyncToken": "cursor-2",
        },
        {
            "items": [{"id": "event-1", "status": "cancelled"}],
            "nextSyncToken": "cursor-3",
        },
    ]
    params_seen = []

    def fake_get(_session, _account, _path, params=None):
        params_seen.append(params)
        return versions.pop(0)

    monkeypatch.setattr(google, "google_get", fake_get)
    assert "1 added" in client.post("/calendar/google/sync").text
    assert "1 updated" in client.post("/calendar/google/sync").text
    assert "1 removed" in client.post("/calendar/google/sync").text
    assert params_seen[0].get("syncToken") is None
    assert params_seen[1]["syncToken"] == "cursor-1"
    with Session(get_engine()) as session:
        event = session.scalar(select(Event))
        assert event.title == "Review"
        assert event.sync_status == "deleted"
    assert client.post("/calendar/google/disconnect").status_code == 200
    with Session(get_engine()) as session:
        assert session.scalar(select(IntegrationAccount)).encrypted_token is None


def test_google_disabled_by_default(tmp_path, monkeypatch):
    monkeypatch.setenv("ENABLE_GOOGLE_CALENDAR", "false")
    get_settings.cache_clear()
    with TestClient(app) as test_client:
        assert test_client.get("/calendar/google").status_code == 404
    get_settings.cache_clear()


def test_paged_sync_failure_rolls_back_and_expired_cursor_recovers(client, monkeypatch):
    with Session(get_engine()) as session:
        account = IntegrationAccount(
            user_id=1,
            provider="google",
            external_user_id="person",
            display_name="person",
            status="connected",
        )
        google.save_credentials(
            account,
            {
                "access_token": "access",
                "refresh_token": "refresh",
                "expires_at": "2099-01-01T00:00:00+00:00",
            },
        )
        session.add(account)
        session.flush()
        calendar = GoogleCalendar(
            account_id=account.id,
            external_id="work",
            name="Work",
            selected=True,
            sync_token="expired",
        )
        session.add(calendar)
        session.commit()
        account_id, calendar_id = account.id, calendar.id

    event = {
        "id": "event-1",
        "summary": "Meeting",
        "start": {"dateTime": "2026-10-09T10:00:00Z"},
        "end": {"dateTime": "2026-10-09T11:00:00Z"},
    }
    calls = []

    def broken_get(_session, _account, _path, params=None):
        calls.append(params.copy())
        if params.get("syncToken"):
            raise httpx.HTTPStatusError(
                "expired",
                request=httpx.Request("GET", "https://example.test"),
                response=httpx.Response(410),
            )
        if not params.get("pageToken"):
            return {"items": [event], "nextPageToken": "page-2"}
        raise RuntimeError("temporary failure")

    monkeypatch.setattr(google, "google_get", broken_get)
    with Session(get_engine()) as session:
        account = session.get(IntegrationAccount, account_id)
        calendar = session.get(GoogleCalendar, calendar_id)
        with pytest.raises(RuntimeError):
            google.sync_calendar(session, account, calendar, "Asia/Kolkata")
    assert calls[0]["syncToken"] == "expired"
    assert "syncToken" not in calls[1]
    with Session(get_engine()) as session:
        assert session.scalars(select(Event)).all() == []
        calendar = session.get(GoogleCalendar, calendar_id)
        assert calendar.sync_token is None
        assert calendar.last_error == "temporary failure"


def test_reminder_export_reconciles_google_popup_events(client, monkeypatch):
    when = datetime.now(UTC) + timedelta(days=2)
    with Session(get_engine()) as session:
        account = IntegrationAccount(
            user_id=1,
            provider="google",
            external_user_id="person",
            display_name="person",
            status="connected",
        )
        google.save_credentials(
            account,
            {
                "access_token": "access",
                "refresh_token": "refresh",
                "expires_at": "2099-01-01T00:00:00+00:00",
                "scope": google.SCOPE,
            },
        )
        session.add(account)
        task = Task(user_id=1, title="Pay invoice")
        session.add(task)
        session.flush()
        reminder = Reminder(
            user_id=1,
            task_id=task.id,
            title="Pay invoice",
            scheduled_at=when,
            status=ReminderStatus.pending,
        )
        session.add(reminder)
        session.commit()
        reminder_id = reminder.id

    calls = []

    def fake_request(method, url, **kwargs):
        calls.append((method, url, kwargs))
        return {"id": kwargs.get("json", {}).get("id", "")}

    monkeypatch.setattr(google, "request_json", fake_request)
    first = client.post("/calendar/google/export-reminders")
    assert "1 added" in first.text
    method, _, options = calls[-1]
    assert method == "POST"
    assert options["json"]["reminders"]["overrides"] == [
        {"method": "popup", "minutes": 0}
    ]
    assert "1 unchanged" in client.post("/calendar/google/export-reminders").text
    assert len(calls) == 1
    with Session(get_engine()) as session:
        reminder = session.get(Reminder, reminder_id)
        reminder.scheduled_at = when + timedelta(hours=1)
        session.commit()
    assert "1 updated" in client.post("/calendar/google/export-reminders").text
    assert calls[-1][0] == "PUT"
    with Session(get_engine()) as session:
        reminder = session.get(Reminder, reminder_id)
        reminder.status = ReminderStatus.cancelled
        session.commit()
    assert "1 removed" in client.post("/calendar/google/export-reminders").text
    assert calls[-1][0] == "DELETE"
    with Session(get_engine()) as session:
        assert session.get(GoogleReminderExport, reminder_id) is None
