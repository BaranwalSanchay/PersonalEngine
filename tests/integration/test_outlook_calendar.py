"""Outlook integration with mocked Microsoft sign-in and Graph responses."""

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_engine
from app.main import app
from app.models import Event, IntegrationAccount, OutlookCalendar
from app.services import outlook_calendar_service as outlook


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv(
        "DATABASE_URL", f"sqlite:///{(tmp_path / 'outlook.db').as_posix()}"
    )
    monkeypatch.setenv("ENABLE_REMINDER_SCHEDULER", "false")
    monkeypatch.setenv("ENABLE_RECURRENCE_SCHEDULER", "false")
    monkeypatch.setenv("ENABLE_MICROSOFT_CALENDAR", "true")
    monkeypatch.setenv("MS_CLIENT_ID", "mock-client")
    monkeypatch.setenv("MS_CLIENT_SECRET", "mock-secret")
    monkeypatch.setenv("APP_SECRET_KEY", "test-only-encryption-key")
    get_settings.cache_clear()
    get_engine.cache_clear()
    command.upgrade(Config("alembic.ini"), "head")
    with TestClient(app) as test_client:
        yield test_client
    get_engine().dispose()
    get_engine.cache_clear()
    get_settings.cache_clear()


class FakeMsalApp:
    def initiate_auth_code_flow(self, **_kwargs):
        return {
            "auth_uri": "https://login.microsoftonline.com/mock",
            "state": "state-123",
        }

    def acquire_token_by_auth_code_flow(self, flow, response):
        assert flow["state"] == response["state"]
        return {"access_token": "access"}


def event_item(subject="Meeting"):
    return {
        "id": "immutable-event-id",
        "subject": subject,
        "start": {"dateTime": "2026-10-09T10:00:00", "timeZone": "UTC"},
        "end": {"dateTime": "2026-10-09T11:00:00", "timeZone": "UTC"},
    }


def test_outlook_connect_sync_update_delete_and_disconnect(client, monkeypatch):
    monkeypatch.setattr(outlook, "build_app", lambda _cache=None: FakeMsalApp())
    monkeypatch.setattr(
        outlook,
        "graph_request",
        lambda _url, _token, _params=None: {
            "id": "ms-user",
            "mail": "person@example.test",
        },
    )
    monkeypatch.setattr(
        outlook, "list_calendars", lambda session, account: _calendars(session, account)
    )
    response = client.get("/calendar/outlook/connect", follow_redirects=False)
    assert response.status_code == 307
    assert response.headers["location"].startswith("https://login.microsoftonline.com/")
    assert client.get("/calendar/outlook/callback?code=ok&state=bad").status_code == 400
    assert (
        client.get("/calendar/outlook/callback?code=ok&state=state-123").status_code
        == 200
    )
    with Session(get_engine()) as session:
        account = session.scalar(select(IntegrationAccount))
        calendars = list(
            session.scalars(select(OutlookCalendar).order_by(OutlookCalendar.id))
        )
        assert account.encrypted_token and "access" not in account.encrypted_token
        default_id, other_id = calendars[0].id, calendars[1].id
    assert (
        client.post(
            "/calendar/outlook/calendars", data={"selected": [default_id, other_id]}
        ).status_code
        == 200
    )

    responses = [
        {
            "value": [event_item()],
            "@odata.deltaLink": (
                f"{outlook.GRAPH_ROOT}/me/calendarView/delta?$deltatoken=one"
            ),
        },
        {
            "value": [
                {
                    "id": "other-event",
                    **{k: v for k, v in event_item("Other").items() if k != "id"},
                }
            ]
        },
        {
            "value": [event_item("Review")],
            "@odata.deltaLink": (
                f"{outlook.GRAPH_ROOT}/me/calendarView/delta?$deltatoken=two"
            ),
        },
        {
            "value": [
                {
                    "id": "other-event",
                    **{k: v for k, v in event_item("Other").items() if k != "id"},
                }
            ]
        },
        {
            "value": [{"id": "immutable-event-id", "@removed": {"reason": "deleted"}}],
            "@odata.deltaLink": (
                f"{outlook.GRAPH_ROOT}/me/calendarView/delta?$deltatoken=three"
            ),
        },
        {
            "value": [
                {
                    "id": "other-event",
                    **{k: v for k, v in event_item("Other").items() if k != "id"},
                }
            ]
        },
    ]
    seen_urls = []

    def fake_get(_session, _account, url, _params=None):
        seen_urls.append(url)
        return responses.pop(0)

    monkeypatch.setattr(outlook, "graph_get", fake_get)
    assert "2 added" in client.post("/calendar/outlook/sync").text
    assert "1 updated" in client.post("/calendar/outlook/sync").text
    assert "1 removed" in client.post("/calendar/outlook/sync").text
    assert "deltatoken=one" in seen_urls[2]
    assert "/calendars/other/calendarView" in seen_urls[3]
    with Session(get_engine()) as session:
        events = list(
            session.scalars(select(Event).where(Event.external_provider == "outlook"))
        )
        assert len(events) == 2
        assert (
            next(e for e in events if e.external_id == "immutable-event-id").sync_status
            == "deleted"
        )
        assert (
            next(e for e in events if e.external_id == "other-event").sync_status
            == "synced"
        )
    assert client.post("/calendar/outlook/disconnect").status_code == 200
    with Session(get_engine()) as session:
        assert session.scalar(select(IntegrationAccount)).encrypted_token is None


def _calendars(session, account):
    session.add_all(
        [
            OutlookCalendar(
                account_id=account.id,
                external_id="default",
                name="Default",
                is_default=True,
            ),
            OutlookCalendar(
                account_id=account.id,
                external_id="other",
                name="Other",
                is_default=False,
            ),
        ]
    )
    session.commit()
    return list(session.scalars(select(OutlookCalendar)))


def test_graph_continuation_url_is_restricted():
    with pytest.raises(ValueError):
        outlook.graph_request("https://evil.example/v1.0/me", "token")


def test_outlook_sync_failure_rolls_back_all_pages(client, monkeypatch):
    with Session(get_engine()) as session:
        account = IntegrationAccount(
            user_id=1,
            provider="outlook",
            external_user_id="ms-user",
            status="connected",
        )
        session.add(account)
        session.flush()
        calendar = OutlookCalendar(
            account_id=account.id,
            external_id="default",
            name="Default",
            is_default=True,
            selected=True,
        )
        session.add(calendar)
        session.commit()
        account_id, calendar_id = account.id, calendar.id

    def broken_get(_session, _account, url, _params=None):
        if "page-two" in url:
            raise RuntimeError("temporary failure")
        return {
            "value": [event_item()],
            "@odata.nextLink": f"{outlook.GRAPH_ROOT}/page-two",
        }

    monkeypatch.setattr(outlook, "graph_get", broken_get)
    with Session(get_engine()) as session:
        with pytest.raises(RuntimeError):
            outlook.sync_calendar(
                session,
                session.get(IntegrationAccount, account_id),
                session.get(OutlookCalendar, calendar_id),
            )
    with Session(get_engine()) as session:
        assert session.scalars(select(Event)).all() == []
        assert (
            session.get(OutlookCalendar, calendar_id).last_error == "temporary failure"
        )


def test_outlook_disabled_by_default(client, monkeypatch):
    monkeypatch.setenv("ENABLE_MICROSOFT_CALENDAR", "false")
    get_settings.cache_clear()
    assert client.get("/calendar/outlook").status_code == 404
    get_settings.cache_clear()
