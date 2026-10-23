# Telegram capture while your computer is off

This service stores text captures online and imports them into Engine when its
local Telegram task runs again. The local Engine app and database stay private.
The cloud inbox needs HTTPS and a persistent disk. The Docker image runs one
replica; mount its disk at `/data`. An ephemeral filesystem will lose captures.

## Deploy the inbox

Build from the repository root using `cloud/Dockerfile`. Only `cloud/` is copied
into the image; do not upload `.env` or `engine.db`.

Set these variables on the hosting service:

```dotenv
RELAY_DATABASE=/data/telegram-inbox.sqlite3
RELAY_ALLOWED_CHAT_IDS=YOUR_NUMERIC_CHAT_ID
RELAY_ALLOWED_USER_IDS=
RELAY_WEBHOOK_SECRET=GENERATE_A_UNIQUE_SECRET
RELAY_SYNC_SECRET=GENERATE_ANOTHER_UNIQUE_SECRET
```

Generate each secret separately with
`python -c "import secrets; print(secrets.token_urlsafe(48))"`. Both secrets must
have at least 32 characters. The webhook secret accepts letters, numbers, `_`,
and `-`. The relay does not need your Telegram bot token.

For hosts that run Python directly, install `cloud/requirements.txt` and run
`uvicorn cloud.telegram_relay:create_app --factory --host 0.0.0.0 --port 8080`.
Use the port required by the host. Verify `/health` returns `{"status":"ok"}`.

## Connect Engine after the inbox is deployed

Keep the existing bot token and allowed chat IDs in your local `.env`. Add:

```dotenv
TELEGRAM_MODE=relay
TELEGRAM_RELAY_URL=https://YOUR_DEPLOYED_HOST
TELEGRAM_RELAY_SYNC_SECRET=SAME_VALUE_AS_RELAY_SYNC_SECRET
TELEGRAM_WEBHOOK_SECRET=SAME_VALUE_AS_RELAY_WEBHOOK_SECRET
TELEGRAM_RELAY_POLL_SECONDS=15
```

Stop the **Engine Telegram** scheduled task before switching modes. Then run:

```powershell
.\.venv\Scripts\python.exe -m scripts.connect_telegram_relay
Start-ScheduledTask -TaskName 'Engine Telegram'
```

The connector checks health and sync authentication before registering the
webhook. It preserves pending Telegram messages. Do not run a polling bot for
the same token while a webhook is configured.

## Behavior and verification

Send `/task Offline test tomorrow 8 PM` with the computer shut down. The bot
should acknowledge that it saved the message to the cloud inbox. Start Engine
when the computer is online again: the Telegram task imports within about
15 seconds. Verify one task appears and restart sync to check it stays unique.

Captures use their original Telegram message date, so relative dates do not move
forward when sync happens later. A committed capture has a stable replay key,
so an interrupted sync can retry safely. Message text is removed from the cloud
inbox only after local save; update IDs remain to prevent duplicate webhooks.
Back up the persistent cloud volume and the local Engine database separately.

Cloud capture supports plain text, `/task`, `/remind`, and `/event`. It queues
captures rather than editing existing items while the computer is off. Existing
Telegram action buttons direct users to Engine in this mode. Voice and files
are not captured. Cloud receipt replies use Telegram's webhook response API;
delivery of the reply is best effort, separate from durable storage.

To return to local polling, stop the Telegram task, delete the webhook using
Telegram's `deleteWebhook` API **without** dropping pending updates, set
`TELEGRAM_MODE=polling`, and restart the task. Drain the cloud inbox first;
unsynced cloud captures do not transfer back to Telegram.
