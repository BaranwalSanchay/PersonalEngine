"""Durable Telegram inbox; deploy with a persistent volume and HTTPS."""

import json
import secrets
import sqlite3
from contextlib import asynccontextmanager, contextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from pydantic import BaseModel, Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class RelaySettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="RELAY_", extra="ignore")
    database: Path = Path("/data/telegram-inbox.sqlite3")
    webhook_secret: str = Field(min_length=32, pattern=r"^[A-Za-z0-9_-]+$")
    sync_secret: str = Field(min_length=32)
    allowed_chat_ids: str
    allowed_user_ids: str = ""

    @model_validator(mode="after")
    def check_access(self):
        if not numeric_ids(self.allowed_chat_ids):
            raise ValueError("At least one allowed chat ID is required")
        numeric_ids(self.allowed_user_ids)
        if self.sync_secret == self.webhook_secret:
            raise ValueError("Use separate webhook and sync secrets")
        return self


def numeric_ids(value: str) -> set[int]:
    return {int(part.strip()) for part in value.split(",") if part.strip()}


class Ack(BaseModel):
    update_ids: list[int] = Field(min_length=1, max_length=100)


def create_app(settings: RelaySettings | None = None) -> FastAPI:
    settings = settings or RelaySettings()
    chats = numeric_ids(settings.allowed_chat_ids)
    users = numeric_ids(settings.allowed_user_ids)

    @contextmanager
    def database():
        connection = sqlite3.connect(settings.database, timeout=30)
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    @asynccontextmanager
    async def lifespan(_app):
        settings.database.parent.mkdir(parents=True, exist_ok=True)
        with database() as connection:
            connection.execute("PRAGMA journal_mode=WAL")
            connection.execute(
                "CREATE TABLE IF NOT EXISTS updates "
                "(id INTEGER PRIMARY KEY, payload TEXT)"
            )
        yield

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None)

    def sync_auth(authorization: str = Header(default="")):
        if not secrets.compare_digest(
            authorization.encode(), ("Bearer " + settings.sync_secret).encode()
        ):
            raise HTTPException(401, "Unauthorized")

    @app.get("/health")
    def health():
        with database() as connection:
            connection.execute("SELECT 1 FROM updates LIMIT 1")
        return {"status": "ok"}

    @app.post("/telegram")
    async def webhook(request: Request):
        supplied = request.headers.get("X-Telegram-Bot-Api-Secret-Token", "")
        if not secrets.compare_digest(
            supplied.encode(), settings.webhook_secret.encode()
        ):
            raise HTTPException(401, "Unauthorized")
        body = bytearray()
        async for chunk in request.stream():
            body.extend(chunk)
            if len(body) > 65536:
                raise HTTPException(413, "Update too large")
        try:
            update = json.loads(body)
            if not isinstance(update, dict):
                raise ValueError
            update_id = update["update_id"]
            if type(update_id) is not int:
                raise ValueError
        except (ValueError, KeyError):
            raise HTTPException(422, "Invalid Telegram update") from None
        callback = update.get("callback_query") or {}
        message = update.get("message") or callback.get("message") or {}
        chat = message.get("chat") or {}
        sender = callback.get("from") or message.get("from") or {}
        if not (
            chat.get("id") in chats
            and sender.get("id")
            and (not users or sender["id"] in users)
            and (chat.get("type") == "private" or users)
        ):
            return {"ok": True}
        if callback.get("id"):
            return {
                "method": "answerCallbackQuery",
                "callback_query_id": callback["id"],
                "text": "Open Engine to update this item in cloud capture mode.",
                "show_alert": True,
            }
        text = message.get("text", "")
        if not isinstance(text, str) or not text.strip() or len(text) > 5000:
            return {"ok": True}
        if text.startswith("/") and text.split()[0].split("@")[0].lower() not in {
            "/task",
            "/remind",
            "/addtask",
            "/addreminder",
            "/event",
        }:
            return {
                "method": "sendMessage",
                "chat_id": chat["id"],
                "text": (
                    "Send text or use /addtask, /addreminder, or /event to capture."
                ),
            }
        if text.startswith("/") and len(text.split(maxsplit=1)) < 2:
            return {
                "method": "sendMessage",
                "chat_id": chat["id"],
                "text": "Add text after the command, e.g. /addtask Buy groceries.",
            }
        if type(message.get("date")) is not int:
            raise HTTPException(422, "Missing message date")
        # Store only the fields needed for local capture, not the full user profile.
        payload = {
            "update_id": update_id,
            "text": text,
            "date": message["date"],
            "chat_id": chat["id"],
            "chat_type": chat.get("type"),
            "user_id": sender["id"],
        }
        with database() as connection:
            inserted = connection.execute(
                "INSERT OR IGNORE INTO updates (id, payload) VALUES (?, ?)",
                (update_id, json.dumps(payload)),
            ).rowcount
        if not inserted:
            return {"ok": True}
        return {
            "method": "sendMessage",
            "chat_id": chat["id"],
            "text": "Saved to Engine's cloud inbox. It will sync when your computer "
            "is online and Engine's Telegram sync is running.",
        }

    @app.get("/updates", dependencies=[Depends(sync_auth)])
    def updates():
        with database() as connection:
            rows = connection.execute(
                "SELECT payload FROM updates WHERE payload IS NOT NULL "
                "ORDER BY id LIMIT 100"
            ).fetchall()
        return {"updates": [json.loads(row[0]) for row in rows]}

    @app.post("/ack", dependencies=[Depends(sync_auth)])
    def acknowledge(body: Ack):
        with database() as connection:
            # Retain only IDs after syncing, to reject Telegram retries forever.
            connection.executemany(
                "UPDATE updates SET payload = NULL WHERE id = ?",
                [(update_id,) for update_id in body.update_ids],
            )
        return {"ok": True}

    return app
