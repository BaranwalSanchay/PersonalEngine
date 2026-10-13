# Engine

**A private, local workspace for tasks, reminders, projects, and calendar planning.**
Engine runs on your computer and stores its data in SQLite. The web interface works in a browser or as an installable PWA.

| Workspace | What it does |
| --- | --- |
| **Today & Upcoming** | Shows the work and reminders that need attention. |
| **Tasks & Projects** | Organizes work with lists, tags, priorities, subtasks, and repeat rules. |
| **Calendar & Daily plan** | Places work around events and lets you review a proposed schedule before adding it. |
| **Quick Add** | Captures tasks, events, and reminders from short text, including offline captures. |
| **Reminders** | Delivers in-app alerts; optional Google Calendar export can alert through Google. |
| **Analytics & Your data** | Shows trends and provides a portable JSON archive. |

## Start Engine on Windows

If Engine is already installed, click **Start Engine** on the desktop. It starts the local server and opens <http://127.0.0.1:8000/>. Click **Stop Engine** when finished to free its running resources. Closing the browser does not stop the server. Engine does not start automatically at sign-in.

For a first-time installation, use PowerShell from this repository's root. Python 3.12 or newer is required:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
.\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(48))"
```

Paste the generated value into `APP_SECRET_KEY` in `.env`, replacing `replace_me`. Keep the key private and stable: changing it later makes stored calendar credentials unreadable. If `.env` already exists, keep it; do not overwrite your settings.

Then install the on-demand task and desktop shortcuts:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\install_local.ps1
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\create_local_shortcuts.ps1
```

The Start shortcut backs up the SQLite database, applies migrations, and starts Engine in the background. A separate Windows task makes a backup at 2:00 AM when Windows can run the task. Startup errors are logged in `logs/local-app.log`.

### Other systems or manual launch

Create a Python 3.12+ virtual environment, install `requirements.txt`, copy `.env.example` to `.env`, and set a unique `APP_SECRET_KEY`. On macOS or Linux, run:

```sh
.venv/bin/python -m alembic upgrade head
.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

On Windows, `scripts/deploy_local.ps1` performs the backup and migration before starting the server in the current terminal. Use `-Port 8765` to choose a different port; update any OAuth redirect URI to match it.

## Use the workspace

- **Quick Add:** Press `Ctrl+K` (`Cmd+K` on macOS). Review parsed details before saving. When the app is unreachable, captures stay in this browser and can be retried from the Quick Add queue.
- **Tasks:** Use lists, tags, projects, the searchable Task grid, and repeat rules. Suggested next tasks show how their priority score was calculated.
- **Calendar:** Switch between day, week, month, and list views. Drag tasks into time slots, edit events, and use **Daily plan** to approve proposed work blocks.
- **Reminders:** Add more than one reminder to a task or event. In-app delivery requires Engine to be running; browser alerts also require an open Engine tab and browser permission.
- **Your data:** Download a JSON archive from `/data`. Import requires an empty, migrated database. The archive excludes OAuth tokens, so reconnect calendar accounts after a restore.

The PWA can keep its shell and Quick Add available offline. Offline captures are stored in that browser until Engine reconnects; use **Retry now** if they remain queued.

## Google Calendar and reminder alerts

Google Calendar is optional. Engine can import selected Google calendars and export upcoming Engine reminders to your **primary** Google Calendar. Exported reminders become short calendar events with a popup at their scheduled time. This lets Google deliver the alert while Engine is stopped, according to your Google Calendar and device notification settings.

1. In [Google Cloud Console](https://console.cloud.google.com/), enable the **Google Calendar API** for a project. Under **Google Auth platform → Data Access**, add `https://www.googleapis.com/auth/calendar.readonly` and `https://www.googleapis.com/auth/calendar.events`. If the app is **External / Testing**, add the Google account you will use under **Audience → Test users**.
2. Create an OAuth client of type **Web application**. Add this exact authorized redirect URI: `http://127.0.0.1:8000/calendar/google/callback`.
3. In `.env`, set `ENABLE_GOOGLE_CALENDAR=true`, `GOOGLE_CLIENT_ID`, and `GOOGLE_CLIENT_SECRET`. Keep `GOOGLE_REDIRECT_URI` at the same URI registered above. Restart Engine after editing `.env`.
4. In Engine, open **Calendar → Google Calendar**, connect your account, and choose calendars to import if wanted. Click **Sync now** to import events. Click **Export reminders to Google** to create the reminder events.
5. Allow Google Calendar notifications on the device where you want alerts. Export again after adding, editing, snoozing, or cancelling reminders. Existing connections created before export support was added must reconnect once for event access.

Google sign-in showing **Error 403: access_denied** during Testing usually means the selected Google account is not on that project's test-user list. Google OAuth Testing refresh tokens can expire after seven days, so a later export may require reconnecting. The client secret and encrypted refresh token stay local; `.env` and the SQLite database are ignored by Git.

## Other optional integrations

| Integration | Setup |
| --- | --- |
| **Outlook Calendar** | Configure a Microsoft web app with `Calendars.Read` and `User.Read`, then set `ENABLE_MICROSOFT_CALENDAR`, `MS_CLIENT_ID`, `MS_CLIENT_SECRET`, and a matching `MS_REDIRECT_URI` in `.env`. Connect and sync from `/calendar/outlook`. Import is read-only. |
| **ICS files** | Import or export events at `/calendar/ics`. Recurring ICS series are skipped during import. |
| **Voice capture** | Set `ENABLE_VOICE=true` for local transcription through faster-whisper. A model may need a one-time download. |
| **Telegram bot** | Set `ENABLE_TELEGRAM=true`, a bot token, and allowed chat IDs in `.env`; run `.venv/Scripts/python.exe -m app.integrations.telegram.bot` separately. |

## Data, backups, and safety

Engine is a **single-user local app without login**. Keep it bound to `127.0.0.1`; do not expose port 8000 to your network or the public internet. The default database is `engine.db` in the project root. Keep `.env`, the database, and `backups/` private.

The launcher creates a SQLite snapshot before migrations. The daily backup task also writes snapshots to `backups/`. Check that backups are being created and keep an additional copy off this computer. Back up `.env` separately because it contains the key needed to decrypt stored calendar credentials.

The health endpoints are `/health` and `/ready`. FullCalendar Standard is bundled locally; see its [license](app/static/fullcalendar-LICENSE.md).

## Development

Install developer dependencies and run the checks from the repository root:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe scripts\check_environment.py
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe -m ruff check .
```

The FastAPI entry point is `app.main:app`; database changes live in `migrations/versions/`. For a development server with reload, run `.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1`. Stop the desktop-launched instance first because both use port 8000.
