"""ASGI entry point and initial health endpoints."""

import logging
from base64 import b64encode
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from hmac import compare_digest
from pathlib import Path
from time import monotonic

from fastapi import FastAPI, Response
from fastapi.responses import FileResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_engine
from app.jobs.scheduler import start_scheduler
from app.repositories import UserRepository
from app.routes.analytics import router as analytics_router
from app.routes.archive import router as archive_router
from app.routes.calendar import router as calendar_router
from app.routes.capture import router as capture_router
from app.routes.google_calendar import router as google_calendar_router
from app.routes.ics import router as ics_router
from app.routes.organization import router as organization_router
from app.routes.outlook_calendar import router as outlook_calendar_router
from app.routes.planning import router as planning_router
from app.routes.recurrence import router as recurrence_router
from app.routes.reminders import router as reminders_router
from app.routes.search import router as search_router
from app.routes.stage3 import router as stage3_router
from app.routes.thoughtbox import router as thoughtbox_router
from app.routes.voice import router as voice_router
from app.routes.web import router as web_router


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings = get_settings()
    with Session(get_engine()) as session:
        UserRepository(session).local_user(settings.default_timezone)
        session.commit()
    scheduler = start_scheduler()
    try:
        yield
    finally:
        if scheduler is not None:
            scheduler.shutdown(wait=False)


def create_app() -> FastAPI:
    settings = get_settings()
    hosted_password = settings.hosted_access_password
    if settings.app_env == "production" and not hosted_password:
        raise RuntimeError("HOSTED_ACCESS_PASSWORD is required in production")
    hosted_credential = b64encode(f"engine:{hosted_password}".encode())
    logging.basicConfig(
        level=logging.DEBUG if settings.app_env == "development" else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    application = FastAPI(title="Engine", lifespan=lifespan)
    request_times: dict[str, deque[float]] = defaultdict(deque)

    @application.middleware("http")
    async def browser_security(request, call_next):
        if hosted_password and not (
            request.method in {"GET", "HEAD"}
            and request.url.path == "/health"
        ):
            authorization = request.headers.get("authorization", "")
            scheme, _, credential = authorization.partition(" ")
            if scheme.lower() != "basic" or not compare_digest(
                credential.encode(), hosted_credential
            ):
                return PlainTextResponse(
                    "Engine sign-in required",
                    status_code=401,
                    headers={
                        "WWW-Authenticate": 'Basic realm="Engine"',
                        "Cache-Control": "no-store",
                    },
                )
        if request.method not in {"GET", "HEAD", "OPTIONS"}:
            origin = request.headers.get("origin")
            expected = f"{request.url.scheme}://{request.headers.get('host', '')}"
            if (origin and origin != expected) or request.headers.get(
                "sec-fetch-site"
            ) == "cross-site":
                return PlainTextResponse("Cross-site request rejected", status_code=403)
            if request.url.path in {"/api/voice/transcribe", "/api/capture"}:
                client_host = request.client.host if request.client else "unknown"
                key = f"{client_host}:{request.url.path}"
                current = monotonic()
                recent = request_times[key]
                while recent and current - recent[0] > 60:
                    recent.popleft()
                if len(recent) >= 30:
                    return PlainTextResponse("Too many requests", status_code=429)
                recent.append(current)
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "same-origin"
        response.headers["X-Frame-Options"] = "DENY"
        if hosted_password:
            response.headers["Cache-Control"] = "private, no-store"
        return response

    application.mount(
        "/static",
        StaticFiles(directory=Path(__file__).parent / "static"),
        name="static",
    )
    application.include_router(search_router)
    application.include_router(analytics_router)
    application.include_router(archive_router)
    application.include_router(capture_router)
    application.include_router(ics_router)
    application.include_router(google_calendar_router)
    application.include_router(outlook_calendar_router)
    application.include_router(planning_router)
    application.include_router(calendar_router)
    application.include_router(reminders_router)
    application.include_router(organization_router)
    application.include_router(recurrence_router)
    application.include_router(web_router)
    application.include_router(thoughtbox_router)
    application.include_router(stage3_router)
    application.include_router(voice_router)

    @application.get("/manifest.webmanifest", include_in_schema=False)
    def manifest() -> FileResponse:
        return FileResponse(
            Path(__file__).parent / "static" / "manifest.webmanifest",
            media_type="application/manifest+json",
        )

    @application.get("/sw.js", include_in_schema=False)
    def service_worker() -> FileResponse:
        return FileResponse(
            Path(__file__).parent / "static" / "sw.js",
            media_type="text/javascript",
            headers={"Service-Worker-Allowed": "/", "Cache-Control": "no-cache"},
        )

    @application.get("/health")
    def health(response: Response) -> dict[str, str]:
        response.headers["X-Engine-App"] = "engine"
        return {"status": "ok"}

    @application.get("/ready")
    def ready() -> dict[str, str]:
        with get_engine().connect() as connection:
            connection.execute(text("SELECT 1"))
        return {"status": "ready"}

    return application


app = create_app()
