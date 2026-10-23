"""Register a deployed relay as the Telegram webhook, without printing secrets."""

import asyncio
import logging

import httpx
from telegram import Bot

from app.config import get_settings
from app.integrations.telegram.relay import validate_settings


async def main() -> None:
    settings = get_settings()
    validate_settings(settings)
    if settings.telegram_mode != "relay":
        raise ValueError("Set TELEGRAM_MODE=relay before connecting")
    if len(settings.telegram_webhook_secret) < 32:
        raise ValueError("Set TELEGRAM_WEBHOOK_SECRET to the relay's webhook secret")
    base = settings.telegram_relay_url.rstrip("/")
    with httpx.Client(timeout=20, follow_redirects=False) as client:
        client.get(base + "/health").raise_for_status()
        client.get(
            base + "/updates",
            headers={"Authorization": "Bearer " + settings.telegram_relay_sync_secret},
        ).raise_for_status()
    async with Bot(settings.telegram_bot_token) as bot:
        result = await bot.set_webhook(
            url=base + "/telegram",
            secret_token=settings.telegram_webhook_secret,
            allowed_updates=["message", "callback_query"],
            drop_pending_updates=False,
        )
        if not result:
            raise RuntimeError("Telegram did not accept the webhook")
    print("Cloud inbox connected. Restart Engine Telegram to start local sync.")


if __name__ == "__main__":
    logging.getLogger("httpx").setLevel(logging.WARNING)
    try:
        asyncio.run(main())
    except Exception as error:
        message = f"Could not connect cloud inbox: {type(error).__name__}"
        raise SystemExit(message) from None
