"""Pull durable cloud captures into local Engine without public local ports."""

import logging
import time
from datetime import UTC, datetime
from uuid import NAMESPACE_URL, uuid5

import httpx
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.config import Settings
from app.db import get_engine
from app.integrations.telegram.bot import capture_message, ids

logger = logging.getLogger(__name__)


class RelayCapture(BaseModel):
    update_id: int
    text: str = Field(min_length=1, max_length=5000)
    date: int
    chat_id: int
    chat_type: str
    user_id: int


def validate_settings(settings: Settings) -> None:
    url = httpx.URL(settings.telegram_relay_url)
    if (
        url.scheme != "https"
        or not url.host
        or url.userinfo
        or url.query
        or url.fragment
    ):
        raise ValueError("TELEGRAM_RELAY_URL must be a public HTTPS base URL")
    if not settings.enable_telegram or not ids(settings.telegram_allowed_chat_ids):
        raise ValueError("Enable Telegram and configure allowed chat IDs first")
    if not settings.telegram_bot_token:
        raise ValueError("TELEGRAM_BOT_TOKEN is required for capture identity")
    ids(settings.telegram_allowed_user_ids)
    if len(settings.telegram_relay_sync_secret) < 32:
        raise ValueError("TELEGRAM_RELAY_SYNC_SECRET must have at least 32 characters")
    if settings.telegram_relay_poll_seconds < 5:
        raise ValueError("TELEGRAM_RELAY_POLL_SECONDS must be at least 5")


def sync_once(settings: Settings, client: httpx.Client) -> int:
    validate_settings(settings)
    base = settings.telegram_relay_url.rstrip("/")
    headers = {"Authorization": "Bearer " + settings.telegram_relay_sync_secret}
    response = client.get(base + "/updates", headers=headers)
    response.raise_for_status()
    captures = [RelayCapture.model_validate(row) for row in response.json()["updates"]]
    chats = ids(settings.telegram_allowed_chat_ids)
    users = ids(settings.telegram_allowed_user_ids)
    synced = 0
    for capture in captures:
        if not (
            capture.chat_id in chats
            and (not users or capture.user_id in users)
            and (capture.chat_type == "private" or users)
        ):
            logger.warning("Cloud capture rejected by local allowlist")
            continue
        # Telegram update IDs are unique per bot. Include bot ID in the replay key.
        bot_id = settings.telegram_bot_token.split(":", 1)[0]
        if not bot_id:
            raise ValueError("TELEGRAM_BOT_TOKEN is required for capture identity")
        request_id = uuid5(NAMESPACE_URL, f"telegram:{bot_id}:{capture.update_id}")
        try:
            with Session(get_engine()) as session:
                capture_message(
                    session,
                    capture.text,
                    settings,
                    request_id=request_id,
                    captured_at=datetime.fromtimestamp(capture.date, UTC),
                )
        except (ValueError, OverflowError):
            # Preserve rejected text remotely for recovery; later captures can
            # still sync even if one message cannot be parsed locally.
            logger.warning("Cloud capture %s needs review", capture.update_id)
            continue
        # The local capture is committed before deleting the remote text. If this
        # request fails, the same replay key prevents duplicate local items.
        response = client.post(
            base + "/ack",
            headers=headers,
            json={"update_ids": [capture.update_id]},
        )
        response.raise_for_status()
        synced += 1
    if synced:
        logger.info("Synced %s Telegram cloud captures into Engine", synced)
    return synced


def run_sync(settings: Settings) -> None:
    validate_settings(settings)
    logger.info("Telegram cloud sync started")
    with httpx.Client(timeout=30, follow_redirects=False) as client:
        while True:
            try:
                sync_once(settings, client)
            except (httpx.HTTPError, ValueError, KeyError, OverflowError) as error:
                # Keep tokens, message contents, and request headers out of logs.
                logger.warning("Telegram cloud sync retry: %s", type(error).__name__)
            time.sleep(settings.telegram_relay_poll_seconds)
