# Engine

A zero-cost-first personal operating system for tasks, reminders, projects,
calendar planning, capture, search, and optional local AI. The project is being
built in the stages described in [PROJECT_PLAN.md](PROJECT_PLAN.md).

## Development philosophy

- Local-first
- PWA-first
- Deterministic core; AI optional
- Resumable staged implementation

## Setup (Windows PowerShell)

Requires Python 3.12 or newer. From the repository root:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt -r requirements-dev.txt
.\.venv\Scripts\python.exe scripts\check_environment.py
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

## Local deployment

This application has no login. Deploy it only on the same computer that uses it.
For a regular Windows launch, create `.env` from `.env.example`, set a unique
`APP_SECRET_KEY`, and keep `DATABASE_URL` pointed at a private SQLite file.
Install runtime dependencies once, then run the launcher from the repository
root:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
# Edit .env and replace APP_SECRET_KEY=replace_me with a private random value.
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\deploy_local.ps1
```

For on-demand Windows startup, stop the manual launcher with Ctrl+C, then run:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\install_local.ps1
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\create_local_shortcuts.ps1
```

The desktop **Start Engine** shortcut launches the app in the
background and opens it in the browser. **Stop Engine** stops the
server and frees its resources. The app stays running after the terminal or
browser closes until you use Stop or sign out. It does not start at sign-in.
The installer also registers a daily backup task for 2:00 AM. The app is
available at <http://127.0.0.1:8000/> while running. Startup errors are written
to `logs/local-app.log`.
The launcher creates a consistent database snapshot in `backups/` before each
schema migration. Daily backups use SQLite's online backup API and work while
the app is running. Back up `.env` separately; do not change `APP_SECRET_KEY`
after connecting a calendar unless you plan to reconnect it. Check the
`backups/` directory periodically and copy backups off this computer. To stop
the installed tasks, run `Unregister-ScheduledTask -TaskName 'Engine
Local' -Confirm:$false` and likewise for `Engine Backup`.

For a manual launch, `.\scripts\deploy_local.ps1` applies migrations and
starts the app bound to `127.0.0.1`. It accepts `-Port 8765`; pass the same
port to both `install_local.ps1` and `start_local.ps1` if using on-demand startup. Google Calendar OAuth
uses port 8000 by default, so update `GOOGLE_REDIRECT_URI` and the Google OAuth
client if you change ports. Google Calendar outbound reminder export is still
to be implemented; the existing integration only imports Google events.

On macOS/Linux, run `.venv/bin/python -m alembic upgrade head` followed by
`.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000` from the
repository root. Use a process supervisor only after configuring a private
local service account and a backup routine; do not expose this app publicly.

Open <http://127.0.0.1:8000/> for the Today dashboard. The left navigation
opens Inbox, Upcoming, Calendar, Tasks, Tags, and Projects. The Tasks workspace
shows individual tasks and colored one-column lists together; lists and tasks can
be pinned, and completion checkboxes work without opening task details. Manage
reusable colored tags at `/tags`; choose multiple tag tiles when creating or
editing a task. Tasks can be assigned to both a list and a project. Project pages
show task progress, events, and reminders linked to the project's tasks or events.
Inbox items can be organized or converted to tasks, reminders, or events.
Upcoming groups scheduled work, deadlines, reminders, and events.

The Task grid at `/tasks/grid` searches titles, descriptions, tags, projects,
and contexts locally with SQLite FTS5. Use the visible filters or terms such as
`project:thesis priority:high due:<7d`; the grid also supports sorting, column
selection, row edits, and bulk status, tag, and project changes. Search stays
inside the local database. A PostgreSQL full-text adapter is defined for a
later database switch.

Today also shows **Suggested next** tasks with a transparent score. The score
uses manual priority, time until deadline, estimate versus time left, overdue
status, scheduled work today, short tasks, and unfinished subtasks or blocked
status. Open a task to see every point contribution. Scores are recalculated
from current details when the page loads and never change the manual priority.

Use **Daily plan** at `/plan` to set working hours and preview a day of work
blocks. The preview fits unscheduled tasks around calendar events and existing
scheduled work, using each task's estimate (or one hour when none is set).
Choose the blocks you want and click **Add selected blocks to calendar** to
approve them. Changes to the proposal require a fresh review before approval.
Task details also offer **Move to Tonight**, **Move to Tomorrow**, **Find Next
Slot**, **Keep Overdue**, and **Unschedule work**. Scheduling changes retain
task activity history and never replace the deadline.

Open **Analytics** at `/analytics` for completion and overdue trends, estimate
comparisons, project/tag/context breakdowns, backlog age, and a completion-hour
heatmap. **Weekly review** at `/review` lists completed, overdue, waiting, and
upcoming work. Completion hour is a timestamp proxy for productive time; the
charts do not measure actual time spent unless you enter `actual_minutes`.

**Your data** at `/data` downloads a versioned JSON archive and imports it into
an empty, migrated database. The archive preserves local tasks, projects,
events, reminders, and history. OAuth tokens are excluded; reconnect Google or
Outlook after restoration. Import rejects a database with existing workspace
data, and uploads are capped at 25 MB. Keep a private copy of the archive.

The Calendar at `/calendar` has day, week, month, and list views. Select an item
to open its quick editor; edit its title and schedule, change task/event color or
project, duplicate it, or delete/cancel it without navigating away. The calendar
shows
scheduled task work, deadlines, reminders, and events as separate items. Use
the toggles and filters to focus the view. Drag an unscheduled task from the
backlog into a time slot, drag or resize a work block to change its schedule,
or select a slot to create a task or event. Task details include an Unschedule
action that keeps the task and its activity history. FullCalendar Standard is
stored locally under `app/static`; see `app/static/fullcalendar-LICENSE.md`.
Quick Add's project field is a dropdown of existing active projects. Editable
date and time values use the browser's native date and time pickers.

## Optional Google Calendar

Create a Google OAuth web client with the Calendar API enabled and add
`http://localhost:8000/calendar/google/callback` as an authorized redirect URI.
Set `ENABLE_GOOGLE_CALENDAR=true`, `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`,
and a unique `APP_SECRET_KEY` in `.env`. If the app uses a different origin,
set `GOOGLE_REDIRECT_URI` to the matching registered callback URL. Start the
app at that same origin, open `/calendar/google`, connect, choose calendars,
and click **Sync now**. The integration imports events read-only. Subsequent
manual syncs use Google's incremental cursor; a stale cursor triggers a full
resync. Tokens are encrypted in the local database using `APP_SECRET_KEY`, so
keep the secret stable and private. Disconnect clears the token and hides
imported Google events. No Google account is required for the internal calendar.

## Optional Outlook Calendar

Register a Microsoft identity web app with the delegated `Calendars.Read` and
`User.Read` permissions. Add
`http://localhost:8000/calendar/outlook/callback` as its redirect URI. Set
`ENABLE_MICROSOFT_CALENDAR=true`, `MS_CLIENT_ID`, `MS_CLIENT_SECRET`,
`MS_TENANT_ID` (or leave `common`), and a unique `APP_SECRET_KEY` in `.env`.
If the app uses a different origin, set `MS_REDIRECT_URI` to the matching
registered callback. Open `/calendar/outlook`, connect, choose calendars,
and click **Sync now**. Outlook events are imported read-only for a window
spanning the past year and next two years. The default calendar uses Graph
delta sync; other selected calendars are reconciled within that window on
each manual sync. The window is refreshed as it nears its end. The MSAL token
cache is encrypted in the local database. Disconnect clears it and hides the
imported events. A Microsoft account is optional.

Use `/calendar/ics` to import a `.ics` file (up to 5 MB) or export your events.
Imports use event UIDs to avoid duplicates and update changed events. All-day
events retain date-only boundaries. Recurring series are reported as skipped
because recurrence expansion is not implemented. Exports contain events by
default; the optional task export adds VTODO entries with scheduled work and
deadlines kept as separate dates. VTODO entries are not imported.

The Reminders page at `/reminders` manages multiple task or event reminders,
including times relative to a task deadline, scheduled work, or event start.
The app polls due reminders with one APScheduler job every 30 seconds by
default. Delivered reminders appear in the top-bar notification menu; browser
alerts can be enabled there when the browser grants permission. Browser alerts
require an open app tab until the PWA stage. Snooze, acknowledge, and cancel
actions preserve delivery history. Set `ENABLE_REMINDER_SCHEDULER=false` to
disable polling, or adjust `REMINDER_POLL_SECONDS` and
`REMINDER_ESCALATE_ON_FAILURE` in `.env`.

Use **Repeat task** on a task detail page to set a daily, weekday, selected
weekday, every-N-weeks, monthly, yearly, or completion-relative rule. Each
generated task links to the previous occurrence and keeps its own activity
history. Fixed rules keep one upcoming occurrence; an hourly job skips missed
dates after downtime instead of creating a large backlog. Completion-relative
rules generate the next task only when the prior one is completed. Relative
reminders on the original task are copied to generated tasks. Set
`ENABLE_RECURRENCE_SCHEDULER=false` to disable the hourly fixed-rule check.

Quick Add at `/quick-add` accepts short natural-language tasks, events, and
reminders. Press Ctrl+K (Cmd+K on macOS) from any page. Review or edit the
parsed fields before saving. Ambiguous auto-captures keep their original text
as an Inbox task so no information is lost.

The app can be installed as a PWA from a supported browser on localhost or
HTTPS. Its Quick Add page and app shell stay available offline. Captures made
offline are stored in this browser's IndexedDB and replayed when the app
reconnects or is opened again. The queue appears on Quick Add and shows
captures that need review. Each replay carries a request ID to prevent
duplicate items. Captured timestamps preserve the meaning of words such as
"tomorrow" when synchronization happens later. The browser Share menu can
send text and links to Quick Add where the platform supports Web Share Target.

## Optional local voice capture

Set `ENABLE_VOICE=true` to show **Record voice** on Quick Add. The browser asks
for microphone access, records up to 90 seconds, and uploads the recording for
local transcription with faster-whisper. The returned transcript and parsed
fields are editable before saving. Uploads are limited to 10 MB and the
temporary audio file is deleted after transcription or failure. Set
`WHISPER_MODEL` to a faster-whisper model name or local model directory. A model
name may need a one-time free download; later transcription runs locally. Voice
capture requires microphone support and a secure browser context such as
localhost or HTTPS.

## Optional Telegram bot

Set `ENABLE_TELEGRAM=true`, `TELEGRAM_BOT_TOKEN`, and a comma-separated
`TELEGRAM_ALLOWED_CHAT_IDS` in `.env`, then run the bot separately from the web
server after migrations:

```powershell
.\.venv\Scripts\python.exe -m app.integrations.telegram.bot
```

Private chats must have an allowed chat ID. For group chats, also set
`TELEGRAM_ALLOWED_USER_IDS` to the sender IDs you trust. Text and `/task`,
`/remind`, and `/event` commands use the same parser as Quick Add. An unclear
message is saved verbatim to Inbox. Confirmation buttons support Undo, Done,
Snooze, and Tomorrow. Set `TELEGRAM_APP_BASE_URL` to a URL reachable from your
Telegram device to include an Open button. Keep the bot token private.

Long polling is the default. For a hosted HTTPS endpoint, set
`TELEGRAM_MODE=webhook`, `TELEGRAM_WEBHOOK_URL`, and a random
`TELEGRAM_WEBHOOK_SECRET`. The webhook listener defaults to loopback port 8768;
configure `TELEGRAM_WEBHOOK_LISTEN` and `TELEGRAM_WEBHOOK_PORT` for your proxy.
Webhook mode needs the dependency set from the current `requirements.txt`.

`/health` and `/ready` provide health checks. Times in forms use
`DEFAULT_TIMEZONE` and are stored in UTC. Cancelling a task keeps its activity
history. Projects with tasks can be archived; only empty projects can be
deleted. This is still a local single-user prototype.

## Setup (macOS/Linux)

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt -r requirements-dev.txt
.venv/bin/python scripts/check_environment.py
.venv/bin/python -m alembic upgrade head
.venv/bin/python -m pytest
.venv/bin/python -m ruff check .
.venv/bin/python -m uvicorn app.main:app --reload
```

Copy `.env.example` to `.env` to customize local settings. `.env` and local
database files are ignored by Git. Use a unique `APP_SECRET_KEY` before
connecting a calendar, and keep it stable so encrypted tokens remain readable.
This single-user app has no login: run it on loopback (`127.0.0.1`) and do not
expose the port to a network. Browser writes with a foreign Origin or
`Sec-Fetch-Site: cross-site` are rejected, and voice/capture requests have a
per-process rate limit. See [RELEASE_CHECKLIST.md](RELEASE_CHECKLIST.md) before
sharing a build.

## Resume

Read the implementation handoff, `PROJECT_PLAN.md`, and this README. Run the
environment check and tests, then continue at the first unchecked plan item.
