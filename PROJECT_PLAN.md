# Project Plan

Source: [Complete implementation handoff](Engine — Complete LLM Implementation Handoff.md). Check items only after code, tests, and documentation are verified.

## Stage 0 — Repository and Environment

- [x] Create project repository
- [x] Create required directory structure
- [x] Create Python 3.12+ `.venv`
- [x] Verify Python executable points into `.venv`
- [x] Create `requirements.txt`
- [x] Create `requirements-dev.txt`
- [x] Install runtime dependencies
- [x] Install dev dependencies
- [x] Add `.gitignore`
- [x] Add `.env.example`
- [x] Add central settings/config module
- [x] Add FastAPI application
- [x] Add `/health`
- [x] Add `/ready`
- [x] Configure logging
- [x] Configure pytest
- [x] Configure Ruff
- [x] Create environment-check script
- [x] Write README setup instructions
- [x] Run Stage 0 smoke test
- [x] Record Stage 0 checkpoint

### Stage 0 Acceptance Criteria

```text
App starts
Health endpoint returns 200
Test runner succeeds
Secrets are not committed
README setup works from a clean machine
```

---

# Stage 1 — Database and Domain Model

- [x] Configure SQLAlchemy
- [x] Configure SQLite
- [x] Preserve PostgreSQL compatibility
- [x] Configure Alembic
- [x] Create User model
- [x] Create Project model
- [x] Create Task model
- [x] Create Tag model
- [x] Create task/tag association
- [x] Create Reminder model
- [x] Create Event model
- [x] Create RecurrenceRule model
- [x] Create ActivityLog model
- [x] Create IntegrationAccount model
- [x] Add timestamps
- [x] Add ownership fields
- [x] Add enum/status validation
- [x] Create initial migration
- [x] Run migration on fresh SQLite database
- [x] Add repository layer
- [x] Add service layer
- [x] Add CRUD tests
- [x] Add default local user
- [x] Record Stage 1 checkpoint

---

# Stage 2 — Core Task Management

- [x] Build base layout
- [x] Build left navigation
- [x] Add responsive design
- [x] Add dark/light theme variables
- [x] Implement task creation
- [x] Implement task editing
- [x] Implement task detail page
- [x] Implement delete/cancel
- [x] Implement statuses
- [x] Implement priority
- [x] Implement deadline
- [x] Implement scheduled start
- [x] Implement scheduled end
- [x] Implement estimated duration
- [x] Implement actual duration
- [x] Implement description
- [x] Implement tags
- [x] Implement context
- [x] Implement project assignment
- [x] Implement subtasks
- [x] Add Complete action
- [x] Add Reopen action
- [x] Record activity history
- [x] Add validation errors
- [x] Add task UI tests
- [x] Record Stage 2 checkpoint

---

# Stage 3 — Projects, Inbox, Today and Upcoming

## Projects

- [x] Project CRUD
- [x] Project archive
- [x] Project status
- [x] Project accent
- [x] Project task list
- [x] Project completion percentage
- [x] Project overdue count
- [x] Project next-task calculation

## Inbox

- [x] Build Inbox page
- [x] Inbox task state
- [x] Convert to task
- [x] Convert to reminder
- [x] Convert to event
- [x] Assign project
- [x] Assign tags
- [x] Add context
- [x] Schedule item
- [x] Archive/delete

## Today

- [x] Now section
- [x] Top priorities
- [x] Scheduled today
- [x] Due today
- [x] Overdue
- [x] Upcoming deadlines
- [x] Quick wins
- [x] Calendar events
- [x] Waiting/blocked

## Upcoming

- [x] Tomorrow
- [x] Next 7 days
- [x] Next week
- [x] Later
- [x] Add integration tests
- [x] Record Stage 3 checkpoint

---

# Stage 4 — Search and Task Grid

- [x] Implement structured filters
- [x] Implement SQLite FTS5
- [x] Define PostgreSQL FTS adapter
- [x] Search titles
- [x] Search descriptions
- [x] Search tags
- [x] Search projects
- [x] Search contexts
- [x] Filter by status
- [x] Filter by priority
- [x] Filter due date
- [x] Filter scheduled date
- [x] Filter project
- [x] Filter tag
- [x] Filter context
- [x] Filter source
- [x] Filter recurrence
- [x] Build All Tasks grid
- [x] Add sorting
- [x] Add configurable columns
- [x] Add inline edits
- [x] Add bulk status update
- [x] Add bulk tag update
- [x] Add bulk project update
- [x] Implement query syntax
- [x] Implement `project:`
- [x] Implement `tag:`
- [x] Implement `priority:`
- [x] Implement `status:`
- [x] Implement `due:`
- [x] Implement `context:`
- [x] Add search tests
- [x] Record Stage 4 checkpoint

---

# Stage 5 — Internal Calendar

- [x] Integrate FullCalendar Standard
- [x] Add Day view
- [x] Add Week view
- [x] Add Month view
- [x] Add Agenda/List view
- [x] Render tasks
- [x] Render reminders
- [x] Render events
- [x] Render deadlines
- [x] Render completed items optionally
- [x] Add Tasks toggle
- [x] Add Reminders toggle
- [x] Add Events toggle
- [x] Add Deadlines toggle
- [x] Add Completed toggle
- [x] Add project filter
- [x] Add tag filter
- [x] Add context filter
- [x] Add priority filter
- [x] Add status filter
- [x] Add consistent color semantics
- [x] Add project accent
- [x] Distinguish deadline from schedule
- [x] Drag task to schedule
- [x] Resize scheduled task
- [x] Open item details
- [x] Create item from time slot
- [x] Unschedule without deletion
- [x] Preserve reschedule history
- [x] Add calendar tests
- [x] Record Stage 5 checkpoint

---

# Stage 6 — Reminder Engine

- [x] Implement reminder CRUD
- [x] Support multiple reminders per task
- [x] Support event-linked reminders
- [x] Support relative reminders
- [x] Add reminder statuses
- [x] Configure APScheduler
- [x] Add due-reminder polling
- [x] Add safe reminder claiming
- [x] Build in-app notifications
- [x] Implement Snooze
- [x] Implement Acknowledge
- [x] Implement Cancel
- [x] Implement bounded retries
- [x] Add optional escalation
- [x] Add browser notifications
- [x] Handle permission denial
- [x] Save delivery history
- [x] Add reminder timing tests
- [x] Add scheduler tests
- [x] Record Stage 6 checkpoint

---

# Stage 7 — Recurrence

- [x] Add normalized recurrence storage
- [x] Daily
- [x] Weekdays
- [x] Selected weekdays
- [x] Every N weeks
- [x] Monthly
- [x] Yearly
- [x] Completion-relative recurrence
- [x] Generate only next/bounded instances
- [x] Preserve recurrence lineage
- [x] Prevent duplicates
- [x] Handle timezone boundaries
- [x] Add recurrence tests
- [x] Record Stage 7 checkpoint

---

# Stage 8 — Natural-Language Quick Add

- [x] Implement `/api/capture`
- [x] Define capture schema
- [x] Define preview schema
- [x] Add per-field confidence
- [x] Build deterministic parser
- [x] Parse item type
- [x] Parse dates
- [x] Parse relative dates
- [x] Parse times
- [x] Parse priority
- [x] Parse hashtags
- [x] Parse project
- [x] Parse context
- [x] Parse reminders
- [x] Parse recurrence
- [x] Parse duration
- [x] Resolve timezone
- [x] Add low-confidence Inbox fallback
- [x] Add preview-before-save
- [x] Add optional auto-create
- [x] Add Undo
- [x] Add global Quick Add
- [x] Add keyboard shortcut
- [x] Add parser tests
- [x] Record Stage 8 checkpoint

---

# Stage 9 — Telegram Integration

- [x] Add Telegram feature flag
- [x] Read bot token from environment
- [x] Configure allowed users
- [x] Reject unauthorized users
- [x] Implement long polling
- [x] Route text through Capture Service
- [x] Add `/task`
- [x] Add `/remind`
- [x] Add `/event`
- [x] Add natural-language default
- [x] Reply with structured confirmation
- [x] Add Undo
- [x] Add Done
- [x] Add Snooze
- [x] Add Tomorrow
- [x] Add Open in App
- [x] Handle ambiguity
- [x] Add webhook mode
- [x] Add mocked Telegram tests
- [x] Record Stage 9 checkpoint

---

# Stage 10 — PWA and Offline Capture

- [x] Create manifest
- [x] Add icons
- [x] Add service worker
- [x] Make application installable
- [x] Cache app shell
- [x] Add offline indicator
- [x] Add local capture queue
- [x] Retry queue after reconnection
- [x] Prevent duplicates
- [x] Surface conflicts
- [x] Test mobile layout
- [x] Test desktop installation
- [x] Test offline capture
- [x] Add optional Web Share Target
- [x] Record Stage 10 checkpoint

---

# Stage 11 — Voice Capture

- [x] Add voice feature flag
- [x] Add microphone recorder
- [x] Add audio upload endpoint
- [x] Add temporary audio storage
- [x] Integrate faster-whisper
- [x] Add configurable Whisper model
- [x] Transcribe locally
- [x] Send transcript to Capture Service
- [x] Show editable transcript
- [x] Show parsed preview
- [x] Delete temporary audio by default
- [x] Handle microphone denial
- [x] Handle transcription failure
- [x] Add voice integration tests
- [x] Record Stage 11 checkpoint

---

# Stage 12 — ICS

- [x] Implement ICS adapter
- [x] Import `.ics`
- [x] Prevent duplicate imports
- [x] Save source metadata
- [x] Export events
- [x] Define task export behavior
- [x] Support all-day events
- [x] Handle timezone information
- [x] Add fixture tests
- [x] Record Stage 12 checkpoint

---

# Stage 13 — Google Calendar

- [x] Add feature flag
- [x] Configure OAuth
- [x] Build authorization flow
- [x] Securely store tokens
- [x] List calendars
- [x] Choose calendars
- [x] Initial sync
- [x] Incremental sync
- [x] Save external IDs
- [x] Prevent duplicates
- [x] Handle updates
- [x] Handle deletions
- [x] Display sync state
- [x] Add retry/backoff
- [x] Add mocked tests
- [x] Record Stage 13 checkpoint

---

# Stage 14 — Outlook Calendar

- [x] Add Microsoft feature flag
- [x] Add MSAL OAuth
- [x] List calendars
- [x] Select calendars
- [x] Initial sync
- [x] Incremental sync
- [x] Preserve IDs
- [x] Prevent duplicates
- [x] Handle updates
- [x] Handle deletion
- [x] Display sync state
- [x] Add Graph mocks/tests
- [x] Record Stage 14 checkpoint

---

# Stage 15 — Priority Recommendations

- [x] Implement transparent rule-based score
- [x] Add urgency factor
- [x] Add deadline-risk factor
- [x] Add manual priority factor
- [x] Add dependency factor
- [x] Add scheduled-today factor
- [x] Add overdue factor
- [x] Add quick-win factor
- [x] Preserve manual priority separately
- [x] Explain recommendations
- [x] Add scoring tests
- [x] Record Stage 15 checkpoint

---

# Stage 16 — Planning and Smart Rescheduling

- [x] Store working hours
- [x] Detect free calendar slots
- [x] Respect meetings/events
- [x] Respect duration estimates
- [x] Generate proposed daily plan
- [x] Require approval
- [x] Add Move to Tonight
- [x] Add Move to Tomorrow
- [x] Add Find Next Slot
- [x] Add Keep Overdue
- [x] Add Unschedule
- [x] Preserve history
- [x] Add scheduling tests
- [x] Record Stage 16 checkpoint

---

# Stage 17 — Optional Ollama Intelligence

- [ ] Add Ollama feature flag
- [ ] Add health check
- [ ] Configure model
- [ ] Gracefully handle unavailable Ollama
- [ ] Keep deterministic parser first
- [ ] Use AI for ambiguity only
- [ ] Suggest tags
- [ ] Suggest projects
- [ ] Suggest scheduling
- [ ] Interpret complex search
- [ ] Never overwrite manual priority
- [ ] Add mocked Ollama tests
- [ ] Record Stage 17 checkpoint

---

# Stage 18 — Analytics

- [x] Completion counts
- [x] Completion rate
- [x] Overdue count
- [x] Average lateness
- [x] Estimate vs actual
- [x] Rescheduling frequency
- [x] Project breakdown
- [x] Tag breakdown
- [x] Context breakdown
- [x] Created vs completed
- [x] Reminder snooze rate
- [x] Backlog aging
- [x] Productive-hour analysis
- [x] Weekly completion chart
- [x] Overdue trend
- [x] Planned vs actual chart
- [x] Project progress chart
- [x] Weekday/hour heatmap
- [x] Build Weekly Review
- [x] Record Stage 18 checkpoint

---

# Stage 19 — Security and Release Hardening

- [x] Audit ownership checks
- [x] Audit HTML escaping
- [x] Audit CSRF
- [x] Audit cookies
- [x] Audit secrets
- [x] Audit OAuth tokens
- [x] Encrypt integration tokens where practical
- [x] Audit temporary audio handling
- [x] Audit logs
- [x] Add rate limiting where appropriate
- [x] Add full data export
- [x] Add data import
- [x] Run E2E test suite
- [x] Test fresh installation
- [x] Test migrations
- [x] Test offline operation
- [x] Test Telegram outage
- [x] Test calendar provider outage
- [x] Test Ollama disabled
- [x] Test voice disabled
- [x] Verify all optional services can be disabled
- [x] Finalize README
- [x] Create release checklist
- [x] Record final checkpoint

---

# Stage 20 — Task Organization and Calendar Editing

- [x] Add reusable, colored tag tiles with create/edit/delete management
- [x] Add colored, editable task lists with one heading per list
- [x] Show pinned lists and standalone tasks in a responsive task workspace
- [x] Add project links for tasks, events, and linked reminders
- [x] Add calendar quick-edit for tasks, events, reminders, and deadlines
- [x] Support calendar color, duplicate, and delete actions
- [x] Add direct completion controls to task and reminder overviews
- [x] Populate Quick Add project selection from active projects
- [x] Use native date and time pickers across editable date/time fields
- [x] Add schema migration and preserve data archive compatibility
- [x] Add focused integration tests and update user documentation
- [x] Record Stage 20 checkpoint

### Stage 20 Acceptance Criteria

```text
Tags can be reused, colored, edited, removed from tasks, and deleted.
Tasks can be organized into pinned, colored one-column lists.
Projects include task, event, and linked reminder views.
Calendar items can be reviewed and edited without leaving the calendar.
Task and reminder completion is available from overview pages.
Quick Add only offers existing active projects.
Date/time inputs use browser-native date and time pickers.
Existing data and older version-1 archives remain usable.
```

# Deferred Features

Do not build these until the core platform works well.

- [ ] Browser extension
- [ ] Email-to-task
- [ ] File attachments
- [ ] Focus timer
- [ ] Pomodoro
- [ ] Habit tracking
- [ ] Goals
- [ ] Location reminders
- [ ] Shared projects
- [ ] Native Android app
- [ ] Native iOS app
- [ ] Vector search
- [ ] Automated weekly email summaries

---


# Progress Log


## 2026-10-08 — Session 1

**Active stage:** Stage 1 — Database and Domain Model

**Completed this session:**
- [x] Stage 0 repository and environment setup, including project-specific Python 3.12 virtual environment, dependency installation, app shell, configuration, health endpoints, and development checks.

**Tests executed:**
- `.\.venv\Scripts\python.exe scripts\check_environment.py`
- `.\.venv\Scripts\python.exe -m pytest -q`
- `.\.venv\Scripts\python.exe -m ruff check .`

**Results:** Environment ready; 1 test passed; Ruff passed. TestClient emitted one upstream Starlette deprecation warning.

**Decisions made:** Kept the handoff's exact initial dependency lists and copied it to `MASTER_IMPLEMENTATION_SPEC.md` for the resume protocol. Initialized a local Git repository without committing files.

**Known issues:** No database or task features exist yet; these begin in Stage 1. Git commands in this sandbox require a command-scoped `safe.directory` setting due to workspace ownership.

**Blockers:** None.

**First unchecked task for next session:**
- [ ] Configure SQLAlchemy

**Resume notes:** Use `.\.venv\Scripts\python.exe` for all Python commands. Continue Stage 1 and preserve the handoff's stage order.

## 2026-10-08 — Session 2

**Active stage:** Stage 2 — Core Task Management

**Completed this session:**
- [x] Stage 1 domain models, SQLite and PostgreSQL-compatible SQLAlchemy configuration, Alembic migration, repository and task service layers, local user bootstrap, and migration/CRUD tests.

**Tests executed:**
- `.\.venv\Scripts\python.exe -m pytest -q`
- `.\.venv\Scripts\python.exe -m ruff check .`
- `.\.venv\Scripts\python.exe -m ruff format --check .`
- `.\.venv\Scripts\python.exe -m alembic check`
- `.\.venv\Scripts\python.exe -m alembic current`
- PostgreSQL `CreateTable` compilation for all 10 tables.

**Results:** 4 tests passed; Ruff passed; Alembic reports no drift and is at revision `22fc5f7b0e78`. One upstream Starlette TestClient deprecation warning remains. PostgreSQL DDL compilation passed, but no PostgreSQL server was used.

**Decisions made:** Task deletion is represented by cancellation in the service to preserve history. The local user is created at application startup after migrations. A SQLite migration-connection transaction issue was fixed; the local development database was stamped after its schema had already been created.

**Known issues:** No user-facing task UI exists yet. SQLite does not retain timezone offsets in `DateTime` columns; application services should consistently use UTC and the configured user timezone for display.

**Blockers:** None.

**First unchecked task for next session:**
- [ ] Build base layout

**Resume notes:** Run `.\.venv\Scripts\python.exe -m alembic upgrade head` before starting the app. Continue Stage 2 without changing the Stage 1 schema unless a test exposes a defect.

## 2026-10-08 — Session 3

**Active stage:** Stage 3 — Projects, Inbox, Today and Upcoming

**Completed this session:**
- [x] Stage 2 server-rendered task list, task form, detail view, responsive navigation, theme toggle, task actions, tags, subtasks, project selection, validation, and activity history.

**Tests executed:**
- `.\.venv\Scripts\python.exe -m pytest -q`
- `.\.venv\Scripts\python.exe -m ruff check .`
- `.\.venv\Scripts\python.exe -m ruff format --check .`
- `.\.venv\Scripts\python.exe -m alembic check`
- Headless Edge desktop and mobile visual smoke screenshots via `scripts/smoke_ui.py`.

**Results:** 6 tests passed; Ruff and Alembic passed; desktop and mobile task pages rendered cleanly. One upstream Starlette TestClient deprecation warning remains.

**Decisions made:** Task cancellation preserves history instead of hard deleting. Forms convert local `DEFAULT_TIMEZONE` values to UTC and display saved values in the configured timezone. Existing projects can be assigned; project management UI is in Stage 3.

**Known issues:** Stage 3 views and project creation UI are not implemented yet. Static assets are local, while voice, Telegram, and PWA work remain in later stages.

**Blockers:** None.

**First unchecked task for next session:**
- [ ] Project CRUD

**Resume notes:** Run migrations and tests, then implement Stage 3 project, Inbox, Today, and Upcoming views. Screenshots are in ignored `tmp/` and are disposable.

## 2026-10-08 — Session 4

**Active stage:** Stage 4 — Search and Task Grid

**Completed this session:**
- [x] Stage 3 project management, progress summaries, Inbox triage and conversion, Today dashboard, Upcoming grouping, and responsive navigation.

**Tests executed:**
- `.\.venv\Scripts\python.exe -m pytest -q`
- `.\.venv\Scripts\python.exe -m ruff check .`
- `.\.venv\Scripts\python.exe -m ruff format --check .`
- `.\.venv\Scripts\python.exe -m alembic check`
- Headless Edge desktop and mobile visual smoke screenshots via `scripts/smoke_ui.py`.

**Results:** 9 tests passed; Ruff and Alembic passed; desktop and mobile pages rendered. One upstream Starlette TestClient deprecation warning remains. No schema migration was needed.

**Decisions made:** Inbox reminder conversion creates a reminder linked to the retained task; event conversion creates a calendar event and cancels the original task to keep its history. Projects with tasks are archived rather than hard deleted. Upcoming lists scheduled work and deadlines separately, even for the same task.

**Known issues:** Reminder delivery, calendar editing, and search are planned for later stages. The local single-user interface has no CSRF protection yet; release hardening remains in Stage 19. The headless screenshots are in ignored `tmp/`.

**Blockers:** None.

**First unchecked task for next session:**
- [ ] Implement structured filters

**Resume notes:** Run migrations and tests, then continue Stage 4 search and task grid. Preserve separate scheduled and deadline fields in filters and results.

## 2026-10-08 — Session 5

**Active stage:** Stage 5 — Internal Calendar

**Completed this session:**
- [x] Stage 4 SQLite FTS5 search with migration backfill and maintenance triggers, PostgreSQL full-text adapter, structured filters and query syntax, task grid, sorting, visible columns, row edits, and bulk status/tag/project actions.

**Tests executed:**
- `.\.venv\Scripts\python.exe -m pytest -q`
- `.\.venv\Scripts\python.exe -m ruff check .`
- `.\.venv\Scripts\python.exe -m ruff format --check .`
- `.\.venv\Scripts\python.exe -m alembic check`
- Headless Edge desktop and mobile visual smoke screenshots via `scripts/smoke_ui.py`.

**Results:** 12 tests passed; Ruff and Alembic passed; search grid rendered on desktop and mobile. One upstream Starlette TestClient deprecation warning remains. PostgreSQL query compiles but has not been executed against a PostgreSQL server.

**Decisions made:** FTS5 indexes task title, description, tags, project, and context and is updated by SQLite triggers. Search and bulk actions always scope task IDs to the local user. Bulk updates commit as one transaction. Undated tasks sort after dated tasks.

**Known issues:** Calendar interaction and full release security hardening remain in later stages. Screenshots are in ignored `tmp/`.

**Blockers:** None.

**First unchecked task for next session:**
- [ ] Integrate FullCalendar Standard

**Resume notes:** Run `.\.venv\Scripts\python.exe -m alembic upgrade head` and tests before continuing. Preserve FTS5 triggers when changing task, tag, or project fields. Stage 5 should distinguish scheduled work from deadlines.

## 2026-10-08 — Session 6

**Active stage:** Stage 6 — Reminder Engine

**Completed this session:**
- [x] Stage 5 local FullCalendar Standard integration, day/week/month/list views, distinct task work blocks and deadline markers, reminder and event display, view toggles, filters, project accents, task backlog dragging, scheduled task moving and resizing, time-slot item creation, item details, unscheduling, and activity history.

**Tests executed:**
- `.\.venv\Scripts\python.exe -m pytest -q`
- `.\.venv\Scripts\python.exe -m ruff check .`
- `.\.venv\Scripts\python.exe -m ruff format --check .`
- `.\.venv\Scripts\python.exe -m alembic check`
- Headless Edge desktop and mobile calendar smoke via `scripts/smoke_ui.py`.

**Results:** Calendar API integration tests and browser smoke passed. FullCalendar Standard assets are stored locally with their license. No schema migration was needed.

**Decisions made:** The calendar reads UTC storage in the local user's timezone. Scheduled work and deadline markers remain distinct; moving or unscheduling a task uses `TaskService.update` so history is retained. Events and reminders are view-only in this stage.

**Known issues:** Drag and resize use FullCalendar's browser interaction API; API integration tests cover the saved schedule and history while the browser smoke covers rendering. Reminder delivery belongs to Stage 6. One upstream Starlette TestClient deprecation warning remains.

**Blockers:** None.

**First unchecked task for next session:**
- [ ] Implement reminder CRUD

**Resume notes:** Run migrations and checks, then continue Stage 6. Keep reminder creation, delivery, and notification state distinct from the read-only calendar feed.

## 2026-10-08 — Session 7

**Active stage:** Stage 7 — Recurrence

**Completed this session:**
- [x] Stage 6 reminder creation, listing, editing, cancellation, task and event links, multiple reminders per target, relative timing, task-anchor rescheduling, one recurring APScheduler poll, conditional claiming with lease recovery, in-app notifications, browser alerts, snooze, acknowledgement, bounded retries, optional escalation, and delivery history.

**Tests executed:**
- `.\.venv\Scripts\python.exe scripts\check_environment.py`
- `.\.venv\Scripts\python.exe -m pytest -q`
- `.\.venv\Scripts\python.exe -m ruff check .`
- `.\.venv\Scripts\python.exe -m ruff format --check .`
- `.\.venv\Scripts\python.exe -m alembic check`
- Headless Edge desktop and mobile UI smoke, including denied browser alert permission.

**Results:** 17 tests passed; Ruff and Alembic passed; Edge UI smoke passed. Migration `163045950c71` upgraded the development database and fresh test databases. One upstream Starlette TestClient deprecation warning remains.

**Decisions made:** In-app delivery is durable in the database; browser alerts are pulled by an open tab with permission. One scheduler job scans reminders in batches. Conditional database updates prevent duplicate claims, a five-minute lease recovers abandoned claims, and delivery attempts are logged. Cancelling preserves reminder history.

**Known issues:** Browser alerts require an open tab until PWA background support is added in Stage 10. Reminder delivery through Telegram belongs to Stage 9. The local development app should run as one scheduler process; multiple workers still use conditional claims, but SQLite concurrency is limited.

**Blockers:** None.

**First unchecked task for next session:**
- [ ] Add normalized recurrence storage

**Resume notes:** Run migrations and tests, then implement Stage 7 recurrence. Reuse reminder timing and activity history while keeping occurrence generation bounded.

## 2026-10-08 — Session 8

**Active stage:** Stage 8 — Natural-Language Quick Add

**Completed this session:**
- [x] Stage 7 normalized recurrence rule metadata and occurrence lineage, daily/weekday/selected-weekday/every-N-weeks/monthly/yearly patterns, completion-relative generation, bounded fixed-rule polling, local-time/DST handling, duplicate prevention, copied relative reminders, series controls, and occurrence history.

**Tests executed:**
- `.\.venv\Scripts\python.exe -m pytest -q`
- `.\.venv\Scripts\python.exe -m ruff check .`
- `.\.venv\Scripts\python.exe -m ruff format --check .`
- `.\.venv\Scripts\python.exe -m alembic check`
- Headless Edge recurrence form and series screenshots using a disposable migrated SQLite database and `scripts/smoke_recurrence_ui.py`.

**Results:** 28 tests passed, including leap-year, month-end, DST, missed-date, completion-relative, and duplicate checks. Ruff and Alembic passed; desktop/mobile recurrence UI rendered. One upstream Starlette TestClient deprecation warning remains.

**Decisions made:** Fixed rules keep one upcoming occurrence and skip missed dates after long downtime. Completion-relative rules wait for task completion. New instances retain a parent occurrence ID and a unique rule/occurrence key; task cancellation preserves lineage. The recurrence poll and reminder poll share one APScheduler instance with independent enable flags.

**Known issues:** Rules can be stopped, but changing an active pattern currently requires a new series. Browser screenshots and the visual test database are ignored under `tmp/`.

**Blockers:** None.

**First unchecked task for next session:**
- [ ] Implement `/api/capture`

**Resume notes:** Run migrations and tests, then implement Stage 8 capture with a deterministic parser and preview-first behavior. Reuse the existing task, reminder, event, and recurrence services instead of creating a separate data path.

## 2026-10-08 — Session 9

**Active stage:** Stage 8 — Natural-Language Quick Add

**Completed this session:** Added a deterministic capture parser, `/api/capture` preview and optional create, save and undo endpoints, a global Quick Add page with Ctrl/Cmd+K, and focused parser/API tests. The parser handles explicit task/event/reminder prefixes, common dates and times, priorities, hashtags, contexts, project names, durations, and simple recurrence. It flags incomplete dates for review.

**Tests executed:** `.\.venv\Scripts\python.exe -m pytest -q`, Ruff check and format check, Alembic check.

**Results:** 31 tests passed. Ruff and Alembic passed. One upstream Starlette TestClient deprecation warning remains.

**Known issues:** The low-confidence Inbox fallback is not implemented. Natural language support remains deliberately narrow: relative reminder offsets, complex date phrases, and compound schedules need further work. The Quick Add page shows parsed values but does not yet offer field editing before save. Stage 8 needs broader parser tests and UI review.

**First unchecked task for next session:** Add low-confidence Inbox fallback.

## 2026-10-08 — Session 10

**Active stage:** Stage 9 — Telegram Integration

**Completed this session:** Finished Stage 8's Inbox fallback for ambiguous auto-captures, editable Quick Add preview, explicit Inbox save, and browser smoke coverage. Added capture tests for reviewed saves, event undo, and recurring-series undo. Unknown projects now trigger the fallback instead of failing auto-create.

**Tests executed:** Full pytest suite, Ruff checks, Alembic check, Node syntax check, and headless Edge Quick Add smoke against a disposable migrated database.

**Results:** All checks passed. The browser smoke exercised mobile preview, Inbox fallback, and Undo.

**Known issues:** Natural language parsing intentionally covers a conservative subset. Relative reminder offsets, multiple reminders in one capture, and complex dates are not interpreted yet. Browser date inputs follow the browser timezone; a browser configured for a different timezone from the local user may show times differently.

**First unchecked task for next session:** Reject unauthorized Telegram users when adding the bot transport. The feature flag, bot token, and allowed chat ID settings already exist in `app/config.py`.

## 2026-10-08 — Session 11

**Active stage:** Stage 10 — PWA and Offline Capture

**Completed this session:** Stage 9 optional Telegram bot transport. Long polling is the default; webhook mode supports an HTTPS URL and secret token. Chat IDs are required, sender IDs can further restrict access, and group chats require sender IDs. `/task`, `/remind`, `/event`, and plain text use the shared capture pipeline. Confirmation messages and Undo, Done, Snooze, Tomorrow, and optional Open buttons are implemented. Added bot startup documentation and mocked transport tests.

**Tests executed:** Full pytest suite, Ruff check and format check, and Alembic check. Telegram transport behavior and bot actions were tested with mocked updates; no live Telegram account was used.

**Results:** All local checks passed. The optional bot is disabled by default and needs a token and allowlist to start.

**Known issues:** Live polling and webhook delivery have not been exercised with Telegram. The webhook extra dependency was added to `requirements.txt`; existing virtual environments need dependency installation before using webhook mode. The Open button appears only when `TELEGRAM_APP_BASE_URL` is configured.

**First unchecked task for next session:** Create PWA manifest.

## 2026-10-08 — Session 12

**Active stage:** Stage 11 — Voice Capture

**Completed this session:** Stage 10 PWA manifest, 192/512 PNG icons, root service worker, offline Quick Add shell, global offline indicator, IndexedDB capture queue, reconnect replay, request ID deduplication with a database constraint, conflict display, captured-time parsing, and a GET Web Share Target. Capture creation across tasks, reminders, and recurrence now commits atomically. Updated the development database to migration `a8b7c6d5e4f3`.

**Tests executed:** Full pytest suite; Ruff check and format check; Alembic check; Node syntax checks; headless Edge mobile offline capture/reconnect smoke and desktop manifest/installability checks.

**Results:** 49 tests passed. Offline capture remained available after disconnect; queued text replayed after reconnect. Browser installability checks found no app errors; the expected private-browser `in-incognito` diagnostic was excluded. API tests cover duplicate replay, changed-payload conflict, original capture timestamp, and PWA assets.

**Known issues:** Synchronization runs when an app tab is open and reconnects, or on the next app load; background sync without an open tab is not implemented. The offline shell is Quick Add, while other pages need the server. Web Share Target availability varies by browser and platform.

**First unchecked task for next session:** Add microphone recorder. The voice feature flag is already present in `app/config.py`.

## 2026-10-08 — Session 13

**Active stage:** Stage 12 — ICS

**Completed this session:** Stage 11 optional browser MediaRecorder flow and local faster-whisper transcription endpoint. Audio uploads are type checked and capped at 10 MB, stored only inside a temporary directory, and removed after transcription or failure. Transcripts enter the shared capture preview and remain editable before saving. The model loads on the first voice request and uses `WHISPER_MODEL`.

**Tests executed:** Full pytest suite; Ruff check and format check; Alembic check; Node syntax checks; headless Edge Quick Add smoke with microphone denial and editable voice preview. Transcription API tests use a mocked speech model.

**Results:** 52 tests passed. The voice route stays disabled unless `ENABLE_VOICE=true`. The browser smoke and upload tests passed.

**Known issues:** A real speech model was not downloaded or exercised in this session. A named model may require a one-time free download and local disk space. Browser recording requires microphone permission and a secure context.

**First unchecked task for next session:** Implement ICS adapter.

## 2026-10-08 — Session 14

**Active stage:** Stage 13 — Google Calendar

**Completed this session:** Stage 12 ICS import and export page, VEVENT UID deduplication and updates, source calendar metadata, all-day and timezone conversion, optional VTODO task export, and fixture-driven tests. Recurring VEVENT series are explicitly skipped with a visible warning.

**Tests executed:** Full pytest suite; Ruff check and format check; Alembic check; headless Edge UI smoke including mobile ICS upload.

**Results:** 55 tests passed; lint, formatting, migration check, and browser smoke passed. One upstream Starlette TestClient deprecation warning remains.

**Known issues:** RRULE series are not expanded on import. VTODO entries are exported optionally and are not imported. No live external calendar connection is implemented yet.

**First unchecked task for next session:** Add the Google Calendar feature flag.

## 2026-10-08 — Session 15

**Active stage:** Stage 14 — Outlook Calendar

**Completed this session:** Stage 13 Google Calendar read-only OAuth connection, encrypted refresh-token storage, calendar listing and selection, manual initial and incremental event sync, event IDs and deduplication, update and deletion handling, expired-cursor recovery, transient HTTP retries, sync status page, disconnect, and setup documentation.

**Tests executed:** Full pytest suite, Ruff check and format check, Alembic check. Google responses were mocked for OAuth, create/update/delete, expired cursor, and paged-sync rollback.

**Results:** 58 tests passed. Alembic detected no pending model changes. Google API behavior has not been exercised with a live account.

**Decisions made:** The integration requests read-only Calendar access and imports into local events. Sync runs on demand. Each selected calendar has its own cursor; full sync reconciles missing events and stores tombstones to preserve reminders and activity references. Tokens are encrypted with a key derived from APP_SECRET_KEY. A Google connection is unavailable until credentials and a non-default secret are configured.

**Known issues:** Live OAuth and API permissions need verification with a real Google account. Sync requires clicking Sync now; background polling is not included. The app still uses the original single-user security model, with broader CSRF hardening scheduled for Stage 19.

**First unchecked task for next session:** Add the Microsoft Calendar feature flag and begin Stage 14.

## 2026-10-08 — Session 16

**Active stage:** Stage 15 — Priority Recommendations

**Completed this session:** Stage 14 optional Outlook Calendar connection with MSAL authorization-code flow, encrypted per-user token cache, calendar listing and selection, manual read-only event import, default-calendar delta cursor, paged full reconciliation for other selected calendars, immutable Graph event IDs, event updates and tombstones, sync state page, disconnect, and setup documentation. Deleted external events are excluded from ICS exports.

**Tests executed:** Full pytest suite, Ruff check and format check, Alembic check. Mocked Graph and MSAL flows cover connection, selection, update, deletion, cursor use, rollback on paged failure, and continuation URL validation.

**Results:** 62 tests passed. Alembic detected no pending model changes. No live Microsoft account or Graph API was exercised.

**Decisions made:** Graph v1.0 delta is used for the default calendar's bounded view. Other calendars use the documented v1.0 calendar-view endpoint and reconcile their selected date window each time. Imported event IDs use the `ImmutableId` preference. The window covers one year back and two years forward, and refreshes before its end.

**Known issues:** Sync is manual; live OAuth and Graph behavior need verification with an account. Non-default calendars are fetched in full within the bounded window on each sync. The app retains its original local single-user security model, with CSRF hardening scheduled for Stage 19.

**First unchecked task for next session:** Implement the transparent rule-based priority score in Stage 15.

## 2026-10-08 — Session 17

**Active stage:** Stage 16 — Planning and Smart Rescheduling

**Completed this session:** Stage 15 transparent priority recommendations. A read-only scoring service combines manual priority, deadline urgency, estimate versus time left, overdue status, scheduled work today, short tasks, and unfinished subtasks or blocked/waiting status. Today lists actionable suggestions, and task detail shows each factor. Deleted external events were also excluded from Today and Upcoming views.

**Tests executed:** Full pytest suite, Ruff check and format check, Alembic check. Focused tests cover deadline boundaries, local scheduled day, quick wins, blocked subtasks, Today suggestions, and preservation of manual priority.

**Results:** 66 tests passed; Ruff and Alembic passed. One upstream Starlette TestClient deprecation warning remains.

**Decisions made:** Scores are computed from current task data on each page load so time-sensitive factors stay fresh. They are recommendations only and do not overwrite `manual_priority`. Unfinished subtasks are treated as the available dependency signal; a separate dependency graph does not exist yet. Completed and cancelled tasks are not recommended.

**Known issues:** The score is not stored in `computed_priority_score`; that column remains available for a future materialized cache or analytics. Suggestions are visible on Today and task detail, with no planning automation yet.

**First unchecked task for next session:** Store working hours and begin Stage 16 planning.

## 2026-10-08 — Session 18

**Active stage:** Stage 17 — Optional Ollama Intelligence

**Completed this session:** Stage 16 working-hours settings, free-slot detection across internal and imported calendar events plus existing task work blocks, estimate-aware daily plan preview, explicit selection and approval, stale-plan rejection, Move to Tonight, Move to Tomorrow, Find Next Slot, Keep Overdue, and existing Unschedule action. Scheduling uses TaskService so schedule and status changes retain activity history; deadlines remain separate.

**Tests executed:** Full pytest suite, Ruff check and format check, Alembic check. Planning tests cover busy meetings and task blocks, estimate durations, preview without mutation, stale approval rejection, selected-block application, working-hour validation, quick actions, overdue work, and a daylight-saving boundary.

**Results:** 71 tests passed; Ruff and Alembic passed. One upstream Starlette TestClient deprecation warning remains.

**Decisions made:** A daily plan is generated from current tasks and events each time it is viewed. The browser submits selected task IDs plus a fingerprint; the server recomputes the proposal and rejects it if it changed. Default working hours are 09:00–18:00 until the user saves their own hours. Unestimated tasks reserve one hour. Overdue deadlines are preserved while allowing future work blocks.

**Known issues:** Working hours are one interval per day and do not yet vary by weekday. A plan is not persisted until approved. Existing local single-user CSRF hardening remains scheduled for Stage 19.

**First unchecked task for next session:** Add Ollama health checking and optional model configuration in Stage 17.

## 2026-10-08 — Session 19

**Active stages:** Stage 18 — Analytics; Stage 19 — Security and Release Hardening. Stage 17 was intentionally skipped at the user's request and remains unchecked.

**Completed this session:** Added analytics dashboard charts and a weekly review from task, project, reminder, and activity history. Added same-origin browser write checks, security response headers, and per-process capture/voice request limits. Added versioned JSON data export and import for a fresh migrated database; OAuth tokens are omitted and imported connections are disconnected. Reviewed ownership, Jinja escaping, OAuth cookies and encryption, temporary audio deletion, and application logs. Updated README and created `RELEASE_CHECKLIST.md`.

**Tests executed:** Full pytest suite, focused archive and Telegram outage tests, Ruff, Alembic check, and headless Edge UI smoke against a disposable fresh migration. Earlier offline capture replay tests and browser offline smoke remain the offline evidence; mocked Google and Outlook paged-sync failure tests cover provider outage rollback.

**Results:** Stage 18 and 19 checklist items passed locally. Analytics and review pages render, HTML escapes task and project names, archive round-trip preserves a task, nonempty import is rejected, and cross-site writes are rejected. Headless Edge smoke passed. Stage 17 remains deferred.

**Known issues:** There is no login; keep the web server bound to loopback. CSRF protection uses Origin and Fetch Metadata browser headers, so public hosting needs authentication and stricter per-request tokens or a trusted proxy policy. Rate limiting is in memory per process. Completion-hour analytics use completion timestamps as a proxy for productive time; overdue history uses current deadlines and cannot reconstruct edited past deadlines. Live Google, Outlook, and Telegram accounts were not exercised. Voice transcription still requires a separately available faster-whisper model. The release checklist records validation needed before use outside localhost.

**First unchecked task for next session:** Stage 17 Ollama health checking when the user chooses to resume that skipped stage. Otherwise, perform live provider and target-device release validation from `RELEASE_CHECKLIST.md`.

## 2026-10-13 — Session 20

**Active stage:** Stage 20 — Task Organization and Calendar Editing

**Completed this session:** Finished reusable colored tags, task lists and pinning, project associations, calendar quick editing and actions, overview completion controls, Quick Add project selection, native date/time inputs, migration and archive compatibility, integration tests, and user documentation. Replaced the reminder overview's completion action with a checkbox and removed its obsolete styling.

**Tests executed:** Full pytest suite (77 tests) before the final reminder-checkbox markup/handler adjustment; focused `tests\integration\test_workspace_organization_calendar.py` after that adjustment; Ruff check.

**Results:** Focused integration tests passed (2 passed); Ruff passed. The full suite previously passed (77 passed). One upstream Starlette TestClient deprecation warning remains.

**Decisions made:** Each task list is a single customizable, color-coded task column, rather than a multi-column board.

**Known issues:** None specific to Stage 20.

**First unchecked task for next session:** Resume deferred Stage 17 Ollama health checking if selected; otherwise continue release validation from `RELEASE_CHECKLIST.md`.
