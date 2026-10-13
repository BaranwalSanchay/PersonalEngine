# Engine — Complete LLM Implementation Handoff

> **Purpose:** This document is intended to be handed directly to another LLM/software-engineering agent so it can implement the platform in stages, maintain progress, stop safely, and resume later without losing context.
>
> The implementation must remain **zero-cost-first**, **local-first**, **PWA-first**, and **AI-optional**.

---

# 1. Product Vision

Build a complete **personal operating system for productivity and personal management**, rather than only a conventional task manager.

The platform should unify:

- Tasks
- Reminders
- Calendar events
- Deadlines
- Projects
- Tags
- Contexts
- Recurring items
- Priorities
- Daily planning
- Search
- Voice capture
- Telegram capture
- Browser/mobile quick capture
- Notifications
- Calendar synchronization
- Activity history
- Personal analytics
- Optional local AI assistance

The fundamental workflow should be:

```text
CAPTURE
   ↓
PARSE
   ↓
ORGANIZE
   ↓
PRIORITIZE
   ↓
PLAN
   ↓
REMIND
   ↓
EXECUTE
   ↓
REVIEW
   ↓
SEARCH / RETRIEVE
```

The application must minimize the friction between thinking about something and reliably storing it.

Example inputs:

```text
Finish thesis dataset comparison Friday 8 PM high priority
remind me tomorrow and two hours before #thesis
```

```text
Call professor tomorrow morning
```

```text
Read this paper sometime this week
```

```text
Every Monday at 9 AM remind me to review placement applications
```

```text
Show high priority thesis tasks due this week
```

---

# 2. Key Product Principles

1. **Capture should be extremely fast.**
2. **Tasks, reminders, events, deadlines and projects must share one consistent data model.**
3. **A deadline and scheduled working time are different concepts.**
4. **Manual priority must never be silently replaced by AI.**
5. **AI must enhance the system, not become a dependency.**
6. **Search must work without external services.**
7. **The prototype must work without paid APIs.**
8. **All quick-capture channels must use the same parser.**
9. **Optional integrations must not break the core application.**
10. **History must be preserved rather than overwritten.**
11. **The user must remain in control of automatic scheduling.**
12. **Every completed development stage should leave a usable application.**
13. **The implementation must be resumable by another LLM.**

---

# 3. Zero-Cost Constraint

The prototype must not require payment to function.

## Do not make these required

```text
Paid OpenAI / Claude / Gemini APIs
Paid vector databases
Algolia
Paid Meilisearch hosting
Twilio or SMS
Paid notification platforms
FullCalendar Premium
Paid database plans
Paid native app deployment
Custom domain
Paid VPS
Paid email service
Paid calendar service
```

## Preferred free/local options

| Requirement | Recommended solution |
|---|---|
| Backend | FastAPI |
| Primary language | Python |
| Frontend | Jinja2 + HTMX + Alpine.js |
| Calendar | FullCalendar Standard |
| Local database | SQLite |
| Hosted database later | PostgreSQL / Supabase free tier |
| Search | SQLite FTS5 / PostgreSQL FTS |
| Scheduling | APScheduler |
| Telegram | Telegram Bot API |
| Voice transcription | faster-whisper |
| Optional AI | Ollama |
| Calendar import | ICS |
| Google Calendar | Google Calendar API |
| Microsoft Calendar | Microsoft Graph |
| Notifications | Browser/PWA notifications |
| Mobile experience | Progressive Web App |
| Authentication | Local single-user initially |
| Hosting | Local machine first; optional free hosting later |

---

# 4. Architectural Direction

Use a **modular monolith** initially.

Do not prematurely create microservices.

Recommended architecture:

```text
                 INPUT SOURCES
                       │
     ┌─────────────────┼────────────────────┐
     │                 │                    │
 Web Quick Add      Telegram             Voice
     │                 │                    │
     └─────────────────┼────────────────────┘
                       │
                       ▼
                CAPTURE SERVICE
                       │
                       ▼
                 PARSER SERVICE
                       │
       ┌───────────────┼────────────────┐
       │               │                │
 Deterministic      Optional         Validation
    parser          Ollama           / confidence
       │               │                │
       └───────────────┼────────────────┘
                       │
                       ▼
                  DOMAIN LAYER
                       │
       ┌───────────────┼─────────────────────┐
       │               │                     │
     Tasks          Reminders              Events
       │               │                     │
 Projects          Recurrence              Calendar
       │               │                     │
       └───────────────┼─────────────────────┘
                       │
                       ▼
                    DATABASE
                       │
        ┌──────────────┼──────────────┐
        │              │              │
      Search         Views        Analytics
        │              │              │
        └──────────────┼──────────────┘
                       │
                       ▼
                   USER INTERFACE
```

---

# 5. Recommended Technology Stack

## Backend

```text
Python 3.12+
FastAPI
Uvicorn
SQLAlchemy 2.x
Alembic
Pydantic
pydantic-settings
```

## Frontend

Use a lightweight server-rendered architecture:

```text
Jinja2
HTMX
Alpine.js
FullCalendar Standard
HTML
CSS
JavaScript
```

This avoids maintaining a completely separate frontend project during the prototype.

## Database

Development:

```text
SQLite
```

Potential hosted deployment:

```text
PostgreSQL
```

The application should use:

```text
DATABASE_URL
```

so the database can later be changed without redesigning the application.

## Scheduler

```text
APScheduler
```

Use one scheduler process that checks for due reminders instead of creating one scheduler job for every reminder.

## Voice

```text
Browser MediaRecorder
+
faster-whisper
```

## Telegram

```text
python-telegram-bot
```

## Optional local AI

```text
Ollama
```

Ollama should be optional and controlled through a feature flag.

---

# 6. Repository Structure

The implementation should approximately follow this structure:

```text
engine/
│
├── README.md
├── MASTER_IMPLEMENTATION_SPEC.md
├── PROJECT_PLAN.md
├── requirements.txt
├── requirements-dev.txt
├── .env.example
├── .gitignore
├── alembic.ini
├── pyproject.toml
│
├── app/
│   ├── __init__.py
│   ├── main.py
│   ├── config.py
│   ├── db.py
│   │
│   ├── models/
│   │   ├── user.py
│   │   ├── task.py
│   │   ├── project.py
│   │   ├── tag.py
│   │   ├── reminder.py
│   │   ├── event.py
│   │   ├── recurrence.py
│   │   ├── activity.py
│   │   └── integration.py
│   │
│   ├── schemas/
│   │
│   ├── repositories/
│   │
│   ├── services/
│   │   ├── capture_service.py
│   │   ├── parser_service.py
│   │   ├── task_service.py
│   │   ├── project_service.py
│   │   ├── reminder_service.py
│   │   ├── recurrence_service.py
│   │   ├── calendar_service.py
│   │   ├── search_service.py
│   │   ├── notification_service.py
│   │   ├── scheduling_service.py
│   │   └── analytics_service.py
│   │
│   ├── integrations/
│   │   ├── telegram/
│   │   ├── ics/
│   │   ├── google_calendar/
│   │   ├── microsoft_calendar/
│   │   └── ollama/
│   │
│   ├── routes/
│   │   ├── web.py
│   │   ├── api_tasks.py
│   │   ├── api_capture.py
│   │   ├── api_calendar.py
│   │   ├── api_search.py
│   │   └── api_integrations.py
│   │
│   ├── templates/
│   │   ├── base.html
│   │   ├── today.html
│   │   ├── inbox.html
│   │   ├── upcoming.html
│   │   ├── calendar.html
│   │   ├── tasks.html
│   │   ├── projects.html
│   │   ├── analytics.html
│   │   └── components/
│   │
│   ├── static/
│   │   ├── css/
│   │   ├── js/
│   │   ├── icons/
│   │   ├── manifest.webmanifest
│   │   └── sw.js
│   │
│   └── jobs/
│       ├── scheduler.py
│       ├── reminder_job.py
│       └── recurrence_job.py
│
├── migrations/
│
├── tests/
│   ├── unit/
│   ├── integration/
│   └── e2e/
│
└── scripts/
    ├── seed.py
    ├── dev.py
    └── check_environment.py
```

---

# 7. Core Data Model

## 7.1 User

Fields:

```text
id
email
username
display_name
timezone
locale
working_hours_start
working_hours_end
created_at
updated_at
```

For the first prototype, create one local user automatically.

Keep `user_id` throughout the schema so multi-user support can be added later.

---

# 8. Task Model

Required fields:

```text
id
user_id
title
description

status
manual_priority
computed_priority_score

start_at
scheduled_start
scheduled_end
deadline

estimated_minutes
actual_minutes

project_id
context

parent_task_id
recurrence_rule_id

source
source_reference

created_at
updated_at
completed_at
cancelled_at
```

## Task statuses

```text
inbox
planned
in_progress
waiting
blocked
deferred
completed
cancelled
```

## Priority values

```text
critical
high
medium
low
someday
```

---

# 9. Important Scheduling Rule

These two fields must never be treated as the same thing:

```text
Deadline
```

means:

> By when does this have to be completed?

Whereas:

```text
Scheduled Start / Scheduled End
```

means:

> When do I intend to work on it?

Example:

```text
Task:
Finish thesis analysis

Scheduled:
Wednesday 2 PM–4 PM

Deadline:
Friday 8 PM
```

Calendar UI should visually distinguish these.

---

# 10. Projects

Project fields:

```text
id
user_id
name
description
status
accent_color
start_date
target_date
archived
created_at
updated_at
```

Project dashboard should calculate:

```text
Completion percentage
Next task
Overdue tasks
Upcoming tasks
Milestones
Recent activity
```

Example:

```text
Bachelor Thesis
├── Literature Review
├── Dataset Preparation
├── Model Development
├── Experiments
└── Final Report
```

---

# 11. Tags

Tags are flexible categorizations.

Examples:

```text
thesis
research
coding
placement
personal
reading
urgent
```

Tasks may contain multiple tags.

---

# 12. Context

Context should describe **where or under what conditions work can be performed**.

Examples:

```text
laptop
phone
home
campus
offline
calls
deep-work
quick-win
```

This allows queries such as:

```text
Show tasks I can complete on my phone.
```

or:

```text
Show deep-work tasks under two hours.
```

---

# 13. Reminders

Reminder fields:

```text
id
user_id

task_id
event_id

title
scheduled_at

channel
status

snoozed_until
sent_at
acknowledged_at

escalation_level
recurrence_rule_id

created_at
updated_at
```

Possible statuses:

```text
pending
due
sent
snoozed
acknowledged
cancelled
failed
```

Multiple reminders per task are required.

Example:

```text
Task deadline: Friday 8 PM

Reminder 1: Thursday 8 PM
Reminder 2: Friday 4 PM
Reminder 3: Friday 7 PM
Reminder 4: Friday 8 PM
```

---

# 14. Calendar Events

Event fields:

```text
id
user_id

title
description

start_at
end_at
all_day

location
calendar_name

external_provider
external_id
sync_status

accent_color

created_at
updated_at
```

Events may later link to:

```text
Preparation tasks
Follow-up tasks
Meeting notes
```

---

# 15. Recurrence

Use normalized recurrence rules.

Prefer compatibility with:

```text
iCalendar RRULE
```

Support:

```text
Every day
Weekdays
Every Monday
Selected weekdays
Every N weeks
Monthly
Yearly
After previous completion
```

Important:

```text
After previous completion
```

should be implemented separately because it is not equivalent to fixed calendar recurrence.

Example:

```text
Clean inbox every 7 days after completion
```

Do not generate hundreds of future tasks.

Only generate:

```text
Next occurrence
```

or a small bounded horizon.

---

# 16. Activity History

Do not silently overwrite meaningful history.

Track events such as:

```text
Task created
Priority changed
Deadline changed
Scheduled
Rescheduled
Reminder created
Reminder snoozed
Task completed
Task reopened
Task cancelled
Calendar event synced
Recurring instance generated
```

Example:

```text
Originally scheduled: Monday
Moved to: Tuesday
Moved to: Thursday
Completed: Friday
```

This history can later power productivity analytics.

---

# 17. Capture System

All input channels should use one common capture pipeline.

Conceptual endpoint:

```http
POST /api/capture
```

Input:

```json
{
  "raw_text": "Finish thesis report Friday 8 PM high priority #thesis",
  "source": "telegram"
}
```

The capture service should return:

```text
Parsed type
Parsed fields
Per-field confidence
Ambiguities
Preview
Suggested action
```

---

# 18. Supported Capture Sources

Required:

```text
Web Quick Add
Full structured form
Telegram
Voice
```

Later:

```text
Browser extension
Mobile Share Target
Email forwarding
```

---

# 19. Natural-Language Parser

Start with deterministic parsing.

Do **not** initially depend on an LLM.

Recognize:

```text
Dates
Relative dates
Times
Deadlines
Priorities
Hashtags
Projects
Contexts
Reminder phrases
Recurrence phrases
Duration estimates
Task / event / reminder intent
```

Example:

```text
Finish thesis comparison Friday 8 PM
high priority
remind me tomorrow and 2 hours before
#thesis
```

Should become:

```text
Type:
Task

Title:
Finish thesis comparison

Deadline:
Friday 8 PM

Priority:
High

Tag:
thesis

Reminder 1:
Tomorrow

Reminder 2:
Two hours before deadline
```

---

# 20. Parser Confidence

Each important field should optionally have a confidence score.

Example:

```json
{
  "title": {
    "value": "Finish thesis comparison",
    "confidence": 0.99
  },
  "deadline": {
    "value": "2026-10-09T20:00:00",
    "confidence": 0.95
  }
}
```

Behavior:

### High confidence

Create automatically if user settings permit.

Show:

```text
Added:
Finish thesis comparison
Friday 8 PM
High
#thesis
```

### Medium confidence

Show structured preview before saving.

### Low confidence

Place item into Inbox.

Never discard user input because parsing failed.

---

# 21. Undo Support

All automatic Quick Add actions should provide:

```text
Undo
```

This is especially important for Telegram and natural-language capture.

---

# 22. Core Navigation

Primary navigation:

```text
Today
Inbox
Upcoming
Calendar
Tasks
Projects
Search
```

Secondary:

```text
Analytics
Integrations
Settings
```

Persistent actions:

```text
Quick Add
Global Search
Command Palette
```

---

# 23. Today View

Today should become the default execution screen.

Sections:

```text
NOW

TOP PRIORITIES

SCHEDULED TODAY

DUE TODAY

OVERDUE

UPCOMING DEADLINES

QUICK WINS

CALENDAR EVENTS

WAITING / BLOCKED
```

Quick actions:

```text
Complete
Reschedule
Snooze
Change priority
Edit
Move to tomorrow
Open project
```

---

# 24. Inbox

Inbox contains:

```text
Unclassified captures
Low-confidence captures
Imported items requiring review
Unprocessed notes
```

Inbox actions:

```text
Convert to task
Convert to reminder
Convert to event
Assign project
Assign tags
Add context
Add deadline
Schedule
Archive
Delete
```

---

# 25. Upcoming View

Suggested grouping:

```text
Tomorrow
Next 7 Days
Next Week
Later
```

Should combine:

```text
Tasks
Reminders
Events
Deadlines
```

---

# 26. All Tasks Grid

Provide a detailed table view.

Columns:

```text
Title
Status
Priority
Project
Deadline
Scheduled date
Estimated time
Context
Tags
Source
```

Capabilities:

```text
Sort
Filter
Hide/show columns
Inline edit
Bulk complete
Bulk change project
Bulk tag
Bulk status update
```

---

# 27. Calendar

Calendar should be a first-class planning environment.

Views:

```text
Day
Week
Month
Agenda / List
```

---

# 28. Calendar Layer Toggles

Users should independently toggle:

```text
Tasks
Reminders
Events
Deadlines
Completed items
```

Example:

```text
[x] Tasks
[x] Events
[ ] Reminders
[x] Deadlines
[ ] Completed
```

---

# 29. Calendar Filters

Support:

```text
Project
Tag
Context
Priority
Status
Source
```

---

# 30. Calendar Color Coding

Avoid giving every tag a random color.

Use consistent meaning.

Example:

```text
Tasks      → one base style
Events     → another
Reminders  → another
Deadlines  → marker/border
Completed  → muted
```

Projects may add an accent.

Priority can use:

```text
Badge
Icon
Border indicator
```

rather than replacing the main item type color.

---

# 31. Calendar Interactions

Allow:

```text
Drag task into time slot
Resize scheduled task
Click for details
Create from empty slot
Move scheduled work
Unschedule task
```

Dragging a task must update:

```text
scheduled_start
scheduled_end
```

not the deadline.

---

# 32. Search

Search should combine:

```text
Full-text search
+
Structured filters
```

Searchable content:

```text
Task title
Description
Tags
Project
Context
```

---

# 33. Structured Search Filters

Support:

```text
Status
Priority
Due date
Scheduled date
Project
Tags
Context
Completion date
Source
Recurring/non-recurring
Reminder presence
```

---

# 34. Search Syntax

Eventually support:

```text
project:thesis
tag:research
priority:high
status:open
due:today
due:<7d
context:laptop
```

Example:

```text
project:thesis priority:high due:<7d
```

The user should not be required to learn this syntax; normal filters must also exist.

---

# 35. Search Technology

Local prototype:

```text
SQLite FTS5
```

Hosted PostgreSQL:

```text
PostgreSQL full-text search
```

Do not add a dedicated search platform until actually needed.

---

# 36. Priority System

Maintain two separate values:

```text
Manual Priority
```

and:

```text
Computed Priority Recommendation
```

Manual values:

```text
Critical
High
Medium
Low
Someday
```

Possible computed score:

```text
Priority Score =
Urgency
+ Deadline Risk
+ Importance
+ Dependency Impact
+ Project Impact
+ Scheduled-Today Factor
```

The UI should explain why something is recommended.

Example:

```text
Recommended because:
• due tomorrow
• blocks two other tasks
• marked high priority
```

---

# 37. Reminder Engine Architecture

Do not create one cron job per reminder.

Use one recurring scheduler process.

Conceptually:

```text
Every minute:

SELECT reminders
WHERE scheduled_at <= NOW()
AND status = 'pending'
```

Then:

```text
Claim reminder
Send notification
Record result
Retry failure if required
```

This architecture can handle thousands of reminders without thousands of scheduler jobs.

---

# 38. Notification Channels

Initial:

```text
In-app
Browser / PWA
Telegram
```

Later:

```text
Email
```

SMS should not be required.

---

# 39. Reminder Actions

Allow:

```text
Snooze
Acknowledge
Mark task done
Move to tomorrow
Open item
Cancel reminder
```

---

# 40. Daily Planning

The platform should eventually suggest a daily plan.

Inputs:

```text
Deadlines
Priority
Estimated duration
Calendar availability
Existing meetings
Working hours
Overdue work
Task dependencies
```

Example output:

```text
09:00–10:30  Thesis analysis
10:30–11:00  Email/admin
11:00–12:00  Meeting
14:00–14:30  Placement application
16:00–17:00  Coding task
```

The user must approve or edit the plan.

Never silently reorganize an entire day.

---

# 41. Missed Task Handling

For missed scheduled work, offer:

```text
Move to tonight
Move to tomorrow
Find next free slot
Keep overdue
Unschedule
Cancel
```

---

# 42. Telegram Bot

Telegram should provide extremely fast remote capture.

Example:

```text
Finish LangGraph notebook Wednesday night,
high priority,
remind me Tuesday.
```

Bot flow:

```text
Telegram message
      ↓
Bot
      ↓
Shared Capture Service
      ↓
Parser
      ↓
Structured object
      ↓
Database
      ↓
Bot confirmation
```

---

# 43. Telegram Commands

Support:

```text
/task
/remind
/event
```

Natural language should remain the default.

---

# 44. Telegram Confirmation

Example:

```text
Added ✓

Finish dataset comparison
Friday 8:00 PM
Priority: High
#thesis
```

Buttons:

```text
Undo
Done
Snooze
Tomorrow
Open
```

---

# 45. Telegram Security

Required:

```text
Authorized Telegram user/chat allowlist
Environment variable token
Webhook secret if webhooks are used
Input validation
No secrets committed to Git
```

Local prototype:

```text
Long polling
```

Hosted deployment:

```text
Webhook
```

---

# 46. Voice Capture

Flow:

```text
Microphone
   ↓
Browser MediaRecorder
   ↓
Temporary audio
   ↓
faster-whisper
   ↓
Transcript
   ↓
Shared Capture Service
   ↓
Preview
   ↓
Save
```

The transcript must be editable before saving.

Temporary audio should be deleted after successful transcription unless explicitly retained.

---

# 47. Progressive Web App

The application should be a PWA.

Required:

```text
manifest.webmanifest
service worker
responsive UI
installability
offline application shell
offline capture queue
```

If the user captures something offline:

```text
Store locally
   ↓
Show pending sync
   ↓
Reconnect
   ↓
Upload
   ↓
Prevent duplicate replay
```

---

# 48. Calendar Integration Strategy

Implement calendar integrations in this order.

## A. Internal calendar

Tasks, reminders, deadlines and events.

## B. ICS

Support:

```text
Import .ics
Export .ics
```

## C. Google Calendar

Support:

```text
OAuth
Calendar selection
Initial sync
Incremental sync
External event IDs
Updates
Deletions
Duplicate prevention
Sync status
```

## D. Microsoft Outlook

Use Microsoft Graph with the same adapter architecture.

---

# 49. Calendar Adapter Interface

Use a generic interface such as:

```python
class CalendarProvider:
    def list_calendars(self): ...

    def initial_sync(self): ...

    def incremental_sync(self): ...

    def create_event(self): ...

    def update_event(self): ...

    def delete_event(self): ...
```

Google-specific fields should not leak into the core event model.

---

# 50. Analytics

Later-stage analytics should include:

```text
Tasks completed this week
Completion rate
Overdue tasks
Average lateness
Estimated vs actual duration
Reschedule frequency
Tasks by project
Tasks by tag
Tasks by context
Tasks created vs completed
Reminder snooze rate
Backlog aging
Productive hours
```

---

# 51. Analytics Visualizations

Recommended:

```text
Weekly completion trend
Overdue trend
Created vs completed trend
Planned vs actual effort
Project progress
Completion heatmap by weekday/hour
Backlog aging distribution
```

Analytics should be informative rather than judgmental.

---

# 52. Personal Weekly Review

Later provide:

```text
Completed this week
Still overdue
Frequently rescheduled
Projects making progress
Projects with no recent work
Tasks waiting too long
Estimated vs actual effort
Upcoming deadlines
```

---

# 53. Optional Local AI

Only add after deterministic functionality works.

Use:

```text
Ollama
```

Possible uses:

```text
Resolve ambiguous natural language
Suggest tags
Suggest project
Suggest priority
Suggest schedule
Interpret complex search
Summarize weekly activity
```

AI must never become required for:

```text
CRUD
Reminders
Deadlines
Recurrence
Calendar persistence
Search basics
```

---

# 54. Security

Required:

```text
Environment-based secrets
Secure cookies in hosted mode
CSRF protection where applicable
HTML escaping
Input validation
ORM queries
User ownership checks
Token protection
Minimal logging of personal data
Temporary audio cleanup
```

Never log:

```text
Passwords
OAuth secrets
Telegram token
Refresh tokens
Entire .env
```

---

# 55. Graceful Failure

Optional integrations must fail independently.

Examples:

```text
Telegram unavailable
→ core app still works

Google Calendar unavailable
→ internal calendar still works

Ollama unavailable
→ deterministic parser still works

Voice fails
→ text input remains available

Push notifications denied
→ in-app reminders still work
```

---

# 56. Environment Configuration

Create:

```text
.env.example
```

with:

```dotenv
APP_ENV=development
APP_SECRET_KEY=replace_me

DATABASE_URL=sqlite:///./engine.db

DEFAULT_TIMEZONE=Asia/Kolkata

ENABLE_TELEGRAM=false
TELEGRAM_BOT_TOKEN=
TELEGRAM_ALLOWED_CHAT_IDS=

ENABLE_GOOGLE_CALENDAR=false
GOOGLE_CLIENT_ID=
GOOGLE_CLIENT_SECRET=

ENABLE_MICROSOFT_CALENDAR=false
MS_CLIENT_ID=
MS_TENANT_ID=common

ENABLE_VOICE=false
WHISPER_MODEL=small

ENABLE_OLLAMA=false
OLLAMA_BASE_URL=http://localhost:11434
OLLAMA_MODEL=

ENABLE_WEB_PUSH=false
VAPID_PUBLIC_KEY=
VAPID_PRIVATE_KEY=
VAPID_SUBJECT=mailto:local@example.com
```

Every optional feature must safely work with its flag set to:

```text
false
```

---

# 57. Virtual Environment Setup

The entire Python backend must run inside a project-specific virtual environment.

## Windows PowerShell

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1

python -m pip install --upgrade pip

pip install -r requirements.txt
pip install -r requirements-dev.txt
```

Verify:

```powershell
python -c "import sys; print(sys.executable)"
```

The output must point to:

```text
.venv
```

---

# 58. macOS / Linux Setup

```bash
python3.12 -m venv .venv

source .venv/bin/activate

python -m pip install --upgrade pip

pip install -r requirements.txt
pip install -r requirements-dev.txt
```

Verify:

```bash
python -c "import sys; print(sys.executable)"
```

---

# 59. requirements.txt

Create exactly this file initially:

```text
# Core web application
fastapi>=0.115,<1
uvicorn[standard]>=0.32,<1
jinja2>=3.1,<4
python-multipart>=0.0.12,<1

# Configuration and validation
pydantic>=2.9,<3
pydantic-settings>=2.5,<3
python-dotenv>=1.0,<2

# Database and migrations
SQLAlchemy>=2.0,<3
alembic>=1.13,<2
aiosqlite>=0.20,<1
psycopg[binary]>=3.2,<4

# Scheduling / dates / recurrence
APScheduler>=3.10,<4
python-dateutil>=2.9,<3
dateparser>=1.2,<2
icalendar>=6.1,<7
recurring-ical-events>=3.3,<4

# HTTP and integrations
httpx>=0.27,<1
requests>=2.32,<3

# Telegram
python-telegram-bot>=21,<23

# Google Calendar
google-api-python-client>=2.150,<3
google-auth>=2.35,<3
google-auth-oauthlib>=1.2,<2
google-auth-httplib2>=0.2,<1

# Microsoft identity
msal>=1.31,<2

# Notifications / Web Push
pywebpush>=2.0,<3
cryptography>=43,<47

# Local voice transcription
faster-whisper>=1.1,<2

# Utilities
orjson>=3.10,<4
tenacity>=9,<10
```

---

# 60. requirements-dev.txt

```text
pytest>=8.3,<9
pytest-asyncio>=0.24,<1
pytest-cov>=5,<7

ruff>=0.7,<1
mypy>=1.13,<2

playwright>=1.48,<2
```

---

# 61. Development Dependency Rule

Whenever the implementing LLM adds a package:

1. Explain why it is needed.
2. Prefer an actively maintained open-source library.
3. Avoid adding it if the standard library is enough.
4. Add runtime dependencies to `requirements.txt`.
5. Add testing/development dependencies to `requirements-dev.txt`.
6. Re-run installation in a clean environment before final release.

---

# 62. Initial Application Commands

After installation:

```bash
alembic upgrade head
```

Then:

```bash
uvicorn app.main:app --reload
```

Application should expose:

```text
GET /health
GET /ready
```

---

# 63. Testing Strategy

## Unit tests

Required for:

```text
Natural-language parser
Date resolution
Recurrence
Priority scoring
Reminder due logic
Scheduling helpers
Search syntax parser
```

## Integration tests

Required for:

```text
Database CRUD
Capture endpoint
Reminder scheduler
Telegram processing
ICS import
Calendar adapters
```

## End-to-end tests

Critical flows:

```text
Create task
Set deadline
Add reminder
Display in Today
Display in Upcoming
Complete task
Search for task
Use Quick Add
Schedule through calendar
Snooze reminder
Generate recurring instance
```

---

# 64. Development Commands

After every coherent feature:

```bash
pytest
```

Then:

```bash
ruff check .
```

For browser tests:

```bash
playwright install
pytest tests/e2e
```

Do not tick an implementation checkbox while relevant tests are failing.

---

# 65. Definition of Done

A checklist item may only become:

```text
[x]
```

when:

1. Code exists.
2. It works.
3. Relevant tests exist.
4. Tests pass.
5. Manual smoke test passes for UI behavior.
6. Required documentation is updated.
7. No known blocker remains for that item.

If only partially implemented:

```text
[ ]
```

must remain unchecked.

Add notes underneath explaining what remains.

---

# 66. LLM Resume Protocol

Every implementation session must begin with:

```text
1. Read MASTER_IMPLEMENTATION_SPEC.md
2. Read PROJECT_PLAN.md
3. Read README.md
4. Inspect latest migrations
5. Activate .venv
6. Run tests
7. Identify active stage
8. Find first unchecked task
9. Inspect existing code
10. Continue implementation
```

Every implementation session should end with:

```text
1. Run tests
2. Run linting
3. Update PROJECT_PLAN.md
4. Tick verified tasks only
5. Write session progress entry
6. Identify exact next unchecked task
7. Stop at a stable point
```

---

# 67. PROJECT_PLAN.md

Create a file called:

```text
PROJECT_PLAN.md
```

with the following checklist.

---

## Stage 0 — Repository and Environment

- [ ] Create project repository
- [ ] Create required directory structure
- [ ] Create Python 3.12+ `.venv`
- [ ] Verify Python executable points into `.venv`
- [ ] Create `requirements.txt`
- [ ] Create `requirements-dev.txt`
- [ ] Install runtime dependencies
- [ ] Install dev dependencies
- [ ] Add `.gitignore`
- [ ] Add `.env.example`
- [ ] Add central settings/config module
- [ ] Add FastAPI application
- [ ] Add `/health`
- [ ] Add `/ready`
- [ ] Configure logging
- [ ] Configure pytest
- [ ] Configure Ruff
- [ ] Create environment-check script
- [ ] Write README setup instructions
- [ ] Run Stage 0 smoke test
- [ ] Record Stage 0 checkpoint

### Stage 0 Acceptance Criteria

```text
App starts
Health endpoint returns 200
Test runner succeeds
Secrets are not committed
README setup works from a clean machine
```

---

# 68. Stage 1 — Database and Domain Model

- [ ] Configure SQLAlchemy
- [ ] Configure SQLite
- [ ] Preserve PostgreSQL compatibility
- [ ] Configure Alembic
- [ ] Create User model
- [ ] Create Project model
- [ ] Create Task model
- [ ] Create Tag model
- [ ] Create task/tag association
- [ ] Create Reminder model
- [ ] Create Event model
- [ ] Create RecurrenceRule model
- [ ] Create ActivityLog model
- [ ] Create IntegrationAccount model
- [ ] Add timestamps
- [ ] Add ownership fields
- [ ] Add enum/status validation
- [ ] Create initial migration
- [ ] Run migration on fresh SQLite database
- [ ] Add repository layer
- [ ] Add service layer
- [ ] Add CRUD tests
- [ ] Add default local user
- [ ] Record Stage 1 checkpoint

---

# 69. Stage 2 — Core Task Management

- [ ] Build base layout
- [ ] Build left navigation
- [ ] Add responsive design
- [ ] Add dark/light theme variables
- [ ] Implement task creation
- [ ] Implement task editing
- [ ] Implement task detail page
- [ ] Implement delete/cancel
- [ ] Implement statuses
- [ ] Implement priority
- [ ] Implement deadline
- [ ] Implement scheduled start
- [ ] Implement scheduled end
- [ ] Implement estimated duration
- [ ] Implement actual duration
- [ ] Implement description
- [ ] Implement tags
- [ ] Implement context
- [ ] Implement project assignment
- [ ] Implement subtasks
- [ ] Add Complete action
- [ ] Add Reopen action
- [ ] Record activity history
- [ ] Add validation errors
- [ ] Add task UI tests
- [ ] Record Stage 2 checkpoint

---

# 70. Stage 3 — Projects, Inbox, Today and Upcoming

## Projects

- [ ] Project CRUD
- [ ] Project archive
- [ ] Project status
- [ ] Project accent
- [ ] Project task list
- [ ] Project completion percentage
- [ ] Project overdue count
- [ ] Project next-task calculation

## Inbox

- [ ] Build Inbox page
- [ ] Inbox task state
- [ ] Convert to task
- [ ] Convert to reminder
- [ ] Convert to event
- [ ] Assign project
- [ ] Assign tags
- [ ] Add context
- [ ] Schedule item
- [ ] Archive/delete

## Today

- [ ] Now section
- [ ] Top priorities
- [ ] Scheduled today
- [ ] Due today
- [ ] Overdue
- [ ] Upcoming deadlines
- [ ] Quick wins
- [ ] Calendar events
- [ ] Waiting/blocked

## Upcoming

- [ ] Tomorrow
- [ ] Next 7 days
- [ ] Next week
- [ ] Later
- [ ] Add integration tests
- [ ] Record Stage 3 checkpoint

---

# 71. Stage 4 — Search and Task Grid

- [ ] Implement structured filters
- [ ] Implement SQLite FTS5
- [ ] Define PostgreSQL FTS adapter
- [ ] Search titles
- [ ] Search descriptions
- [ ] Search tags
- [ ] Search projects
- [ ] Search contexts
- [ ] Filter by status
- [ ] Filter by priority
- [ ] Filter due date
- [ ] Filter scheduled date
- [ ] Filter project
- [ ] Filter tag
- [ ] Filter context
- [ ] Filter source
- [ ] Filter recurrence
- [ ] Build All Tasks grid
- [ ] Add sorting
- [ ] Add configurable columns
- [ ] Add inline edits
- [ ] Add bulk status update
- [ ] Add bulk tag update
- [ ] Add bulk project update
- [ ] Implement query syntax
- [ ] Implement `project:`
- [ ] Implement `tag:`
- [ ] Implement `priority:`
- [ ] Implement `status:`
- [ ] Implement `due:`
- [ ] Implement `context:`
- [ ] Add search tests
- [ ] Record Stage 4 checkpoint

---

# 72. Stage 5 — Internal Calendar

- [ ] Integrate FullCalendar Standard
- [ ] Add Day view
- [ ] Add Week view
- [ ] Add Month view
- [ ] Add Agenda/List view
- [ ] Render tasks
- [ ] Render reminders
- [ ] Render events
- [ ] Render deadlines
- [ ] Render completed items optionally
- [ ] Add Tasks toggle
- [ ] Add Reminders toggle
- [ ] Add Events toggle
- [ ] Add Deadlines toggle
- [ ] Add Completed toggle
- [ ] Add project filter
- [ ] Add tag filter
- [ ] Add context filter
- [ ] Add priority filter
- [ ] Add status filter
- [ ] Add consistent color semantics
- [ ] Add project accent
- [ ] Distinguish deadline from schedule
- [ ] Drag task to schedule
- [ ] Resize scheduled task
- [ ] Open item details
- [ ] Create item from time slot
- [ ] Unschedule without deletion
- [ ] Preserve reschedule history
- [ ] Add calendar tests
- [ ] Record Stage 5 checkpoint

---

# 73. Stage 6 — Reminder Engine

- [ ] Implement reminder CRUD
- [ ] Support multiple reminders per task
- [ ] Support event-linked reminders
- [ ] Support relative reminders
- [ ] Add reminder statuses
- [ ] Configure APScheduler
- [ ] Add due-reminder polling
- [ ] Add safe reminder claiming
- [ ] Build in-app notifications
- [ ] Implement Snooze
- [ ] Implement Acknowledge
- [ ] Implement Cancel
- [ ] Implement bounded retries
- [ ] Add optional escalation
- [ ] Add browser notifications
- [ ] Handle permission denial
- [ ] Save delivery history
- [ ] Add reminder timing tests
- [ ] Add scheduler tests
- [ ] Record Stage 6 checkpoint

---

# 74. Stage 7 — Recurrence

- [ ] Add normalized recurrence storage
- [ ] Daily
- [ ] Weekdays
- [ ] Selected weekdays
- [ ] Every N weeks
- [ ] Monthly
- [ ] Yearly
- [ ] Completion-relative recurrence
- [ ] Generate only next/bounded instances
- [ ] Preserve recurrence lineage
- [ ] Prevent duplicates
- [ ] Handle timezone boundaries
- [ ] Add recurrence tests
- [ ] Record Stage 7 checkpoint

---

# 75. Stage 8 — Natural-Language Quick Add

- [ ] Implement `/api/capture`
- [ ] Define capture schema
- [ ] Define preview schema
- [ ] Add per-field confidence
- [ ] Build deterministic parser
- [ ] Parse item type
- [ ] Parse dates
- [ ] Parse relative dates
- [ ] Parse times
- [ ] Parse priority
- [ ] Parse hashtags
- [ ] Parse project
- [ ] Parse context
- [ ] Parse reminders
- [ ] Parse recurrence
- [ ] Parse duration
- [ ] Resolve timezone
- [ ] Add low-confidence Inbox fallback
- [ ] Add preview-before-save
- [ ] Add optional auto-create
- [ ] Add Undo
- [ ] Add global Quick Add
- [ ] Add keyboard shortcut
- [ ] Add parser tests
- [ ] Record Stage 8 checkpoint

---

# 76. Stage 9 — Telegram Integration

- [ ] Add Telegram feature flag
- [ ] Read bot token from environment
- [ ] Configure allowed users
- [ ] Reject unauthorized users
- [ ] Implement long polling
- [ ] Route text through Capture Service
- [ ] Add `/task`
- [ ] Add `/remind`
- [ ] Add `/event`
- [ ] Add natural-language default
- [ ] Reply with structured confirmation
- [ ] Add Undo
- [ ] Add Done
- [ ] Add Snooze
- [ ] Add Tomorrow
- [ ] Add Open in App
- [ ] Handle ambiguity
- [ ] Add webhook mode
- [ ] Add mocked Telegram tests
- [ ] Record Stage 9 checkpoint

---

# 77. Stage 10 — PWA and Offline Capture

- [ ] Create manifest
- [ ] Add icons
- [ ] Add service worker
- [ ] Make application installable
- [ ] Cache app shell
- [ ] Add offline indicator
- [ ] Add local capture queue
- [ ] Retry queue after reconnection
- [ ] Prevent duplicates
- [ ] Surface conflicts
- [ ] Test mobile layout
- [ ] Test desktop installation
- [ ] Test offline capture
- [ ] Add optional Web Share Target
- [ ] Record Stage 10 checkpoint

---

# 78. Stage 11 — Voice Capture

- [ ] Add voice feature flag
- [ ] Add microphone recorder
- [ ] Add audio upload endpoint
- [ ] Add temporary audio storage
- [ ] Integrate faster-whisper
- [ ] Add configurable Whisper model
- [ ] Transcribe locally
- [ ] Send transcript to Capture Service
- [ ] Show editable transcript
- [ ] Show parsed preview
- [ ] Delete temporary audio by default
- [ ] Handle microphone denial
- [ ] Handle transcription failure
- [ ] Add voice integration tests
- [ ] Record Stage 11 checkpoint

---

# 79. Stage 12 — ICS

- [ ] Implement ICS adapter
- [ ] Import `.ics`
- [ ] Prevent duplicate imports
- [ ] Save source metadata
- [ ] Export events
- [ ] Define task export behavior
- [ ] Support all-day events
- [ ] Handle timezone information
- [ ] Add fixture tests
- [ ] Record Stage 12 checkpoint

---

# 80. Stage 13 — Google Calendar

- [ ] Add feature flag
- [ ] Configure OAuth
- [ ] Build authorization flow
- [ ] Securely store tokens
- [ ] List calendars
- [ ] Choose calendars
- [ ] Initial sync
- [ ] Incremental sync
- [ ] Save external IDs
- [ ] Prevent duplicates
- [ ] Handle updates
- [ ] Handle deletions
- [ ] Display sync state
- [ ] Add retry/backoff
- [ ] Add mocked tests
- [ ] Record Stage 13 checkpoint

---

# 81. Stage 14 — Outlook Calendar

- [ ] Add Microsoft feature flag
- [ ] Add MSAL OAuth
- [ ] List calendars
- [ ] Select calendars
- [ ] Initial sync
- [ ] Incremental sync
- [ ] Preserve IDs
- [ ] Prevent duplicates
- [ ] Handle updates
- [ ] Handle deletion
- [ ] Display sync state
- [ ] Add Graph mocks/tests
- [ ] Record Stage 14 checkpoint

---

# 82. Stage 15 — Priority Recommendations

- [ ] Implement transparent rule-based score
- [ ] Add urgency factor
- [ ] Add deadline-risk factor
- [ ] Add manual priority factor
- [ ] Add dependency factor
- [ ] Add scheduled-today factor
- [ ] Add overdue factor
- [ ] Add quick-win factor
- [ ] Preserve manual priority separately
- [ ] Explain recommendations
- [ ] Add scoring tests
- [ ] Record Stage 15 checkpoint

---

# 83. Stage 16 — Planning and Smart Rescheduling

- [ ] Store working hours
- [ ] Detect free calendar slots
- [ ] Respect meetings/events
- [ ] Respect duration estimates
- [ ] Generate proposed daily plan
- [ ] Require approval
- [ ] Add Move to Tonight
- [ ] Add Move to Tomorrow
- [ ] Add Find Next Slot
- [ ] Add Keep Overdue
- [ ] Add Unschedule
- [ ] Preserve history
- [ ] Add scheduling tests
- [ ] Record Stage 16 checkpoint

---

# 84. Stage 17 — Optional Ollama Intelligence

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

# 85. Stage 18 — Analytics

- [ ] Completion counts
- [ ] Completion rate
- [ ] Overdue count
- [ ] Average lateness
- [ ] Estimate vs actual
- [ ] Rescheduling frequency
- [ ] Project breakdown
- [ ] Tag breakdown
- [ ] Context breakdown
- [ ] Created vs completed
- [ ] Reminder snooze rate
- [ ] Backlog aging
- [ ] Productive-hour analysis
- [ ] Weekly completion chart
- [ ] Overdue trend
- [ ] Planned vs actual chart
- [ ] Project progress chart
- [ ] Weekday/hour heatmap
- [ ] Build Weekly Review
- [ ] Record Stage 18 checkpoint

---

# 86. Stage 19 — Security and Release Hardening

- [ ] Audit ownership checks
- [ ] Audit HTML escaping
- [ ] Audit CSRF
- [ ] Audit cookies
- [ ] Audit secrets
- [ ] Audit OAuth tokens
- [ ] Encrypt integration tokens where practical
- [ ] Audit temporary audio handling
- [ ] Audit logs
- [ ] Add rate limiting where appropriate
- [ ] Add full data export
- [ ] Add data import
- [ ] Run E2E test suite
- [ ] Test fresh installation
- [ ] Test migrations
- [ ] Test offline operation
- [ ] Test Telegram outage
- [ ] Test calendar provider outage
- [ ] Test Ollama disabled
- [ ] Test voice disabled
- [ ] Verify all optional services can be disabled
- [ ] Finalize README
- [ ] Create release checklist
- [ ] Record final checkpoint

---

# 87. Deferred Features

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

# 88. Progress Log Format

At the bottom of `PROJECT_PLAN.md`, maintain:

```markdown
# Progress Log

## YYYY-MM-DD — Session N

**Active stage:**

**Completed this session:**
- [x] ...

**Tests executed:**
- `pytest ...`
- `ruff check .`

**Results:**
- ...

**Decisions made:**
- ...

**Known issues:**
- ...

**Blockers:**
- ...

**First unchecked task for next session:**
- [ ] ...

**Resume notes:**
- ...
```

---

# 89. Important Rule for the Implementing LLM

At the beginning of every coding session, the LLM must explicitly inspect:

```text
PROJECT_PLAN.md
```

and identify:

```text
Current active stage
Last checkpoint
First unchecked task
Known blockers
```

It must **not recreate already-completed features** unless tests show they are broken.

---

# 90. Stable Stopping Point

The agent should stop only when:

```text
Application imports successfully
Relevant tests pass
Migration state is consistent
PROJECT_PLAN.md matches reality
The next task is identified
No half-written file is left broken
```

---

# 91. Suggested README Opening

```markdown
# Engine

A zero-cost-first personal operating system combining tasks,
reminders, projects, calendar planning, natural-language capture,
Telegram input, voice capture, search, notifications and optional
local AI assistance.

## Development philosophy

- Local-first
- Zero-cost-first
- PWA-first
- Deterministic core
- AI optional
- Modular architecture
- Resumable implementation
```

---

# 92. Recommended `.gitignore`

```gitignore
# Python
__pycache__/
*.py[cod]
*.pyo
.pytest_cache/
.mypy_cache/
.ruff_cache/

# Virtual environment
.venv/
venv/

# Environment
.env

# Database
*.db
*.sqlite
*.sqlite3

# Alembic temp artifacts
*.log

# Voice/temp
tmp/
temp/
uploads/tmp/
*.wav
*.webm
*.mp3

# IDE
.vscode/
.idea/

# OS
.DS_Store
Thumbs.db

# Coverage
.coverage
htmlcov/

# Playwright
test-results/
playwright-report/
```

---

# 93. Initial Development Sequence

The implementing LLM should follow this exact high-level order:

```text
Environment
    ↓
Database
    ↓
Task CRUD
    ↓
Projects
    ↓
Inbox
    ↓
Today / Upcoming
    ↓
Search
    ↓
Calendar
    ↓
Reminders
    ↓
Recurrence
    ↓
Natural-language capture
    ↓
Telegram
    ↓
PWA
    ↓
Voice
    ↓
ICS
    ↓
Google Calendar
    ↓
Outlook
    ↓
Priority recommendations
    ↓
Daily planning
    ↓
Optional local AI
    ↓
Analytics
    ↓
Security / release hardening
```

---

# 94. MVP Boundary

The first genuinely useful MVP is complete when these features work:

```text
Task CRUD
Projects
Tags
Contexts
Priority
Deadlines
Scheduling
Today
Inbox
Upcoming
Calendar
Search
Multiple reminders
Recurring tasks
Quick Add
Responsive PWA interface
```

Telegram, voice and external calendars should come immediately after the basic MVP.

---

# 95. Final Product Goal

The finished platform should behave like a personal command center.

The user should be able to say:

```text
Remind me to submit the report Friday evening.
```

or:

```text
Add a high-priority thesis task for Wednesday,
90 minutes, remind me the previous evening.
```

or:

```text
Show everything related to thesis due this week.
```

or:

```text
What can I complete in the next 30 minutes?
```

and the system should translate that into reliable structured information.

The final conceptual workflow is:

```text
THOUGHT
  ↓
CAPTURE
  ↓
UNDERSTANDING
  ↓
STRUCTURED DATA
  ↓
PRIORITIZATION
  ↓
CALENDAR / DAILY PLAN
  ↓
REMINDER
  ↓
EXECUTION
  ↓
HISTORY
  ↓
ANALYTICS
  ↓
BETTER FUTURE PLANNING
```

---

# 96. Task Organization and Calendar Editing Addendum

The task workspace should combine standalone tasks with single-column task
lists. Each list has an editable heading, a color, multiple tasks, and an
independent pin-to-top setting. Tasks can also be pinned and may remain assigned
to a project. Tags are reusable colored tiles: users can create, rename, recolor,
and delete them, then select multiple tags from task forms.

Projects group tasks, calendar events, and reminders linked to those tasks or
events. Lists are task-only. The overall task and reminder pages provide direct
completion controls. Quick Add uses a project dropdown populated from current
active projects.

Calendar items open a quick editor in place. Tasks, events, reminders, and
deadlines can be reviewed there; supported items can be edited, recolored,
duplicated, or deleted/cancelled without leaving the calendar. Date and time
fields should use the browser's native date and time pickers. Database changes
must use Alembic migrations, preserve existing user data, and keep archive
imports compatible with version-1 exports.

# 97. Final Instruction to the Implementing LLM

> Build incrementally.  
> Do not skip stages merely because later features are more interesting.  
> Keep the core application functional after every stage.  
> Keep all paid services optional.  
> Use `PROJECT_PLAN.md` as persistent project memory.  
> Tick only verified tasks.  
> Record progress after every implementation session.  
> Run tests before declaring anything complete.  
> Preserve backwards compatibility wherever reasonable.  
> Prefer simple deterministic systems over unnecessary AI complexity.  
> If a feature cannot currently be completed, leave its checkbox unchecked and document the blocker rather than pretending it is finished.