# Deployment Handoff: Personal Management Platform

## Purpose

Use this document as context when preparing deployment in a future engineering
session. The goal is to make the platform available when needed while allowing
changes to be made in this repository and then applied to the deployed instance.
The user has not selected a hosting option yet. Do not provision infrastructure,
publish the application, or assume a hosting provider without confirming the
choice.

## Product and implementation context

- This is a single-user personal management platform: tasks, projects, calendar,
  reminders, planning, capture, analytics, and optional integrations.
- The application is a Python/FastAPI web app with server-rendered pages and
  static assets. Runtime dependencies are in `requirements.txt`; migrations use
  Alembic.
- The default database is a local SQLite file (`sqlite:///./personal_manager.db`).
  The app reads `DATABASE_URL`, so another SQL database may be configurable, but
  do not assume the complete application has been verified for production
  PostgreSQL.
- Application configuration is in `app/config.py`, loaded from environment
  variables and `.env`. Integration switches default to off.
- `app/main.py` provides `/health` and `/ready`, runs database initialization
  and starts the scheduler in application lifespan, and applies browser
  security headers and basic cross-origin request checks.
- The Windows local launcher is `scripts/deploy_local.ps1`. It applies Alembic
  migrations, starts Uvicorn bound to `127.0.0.1`, and remains in the terminal.
- Existing deployment instructions and feature descriptions are in `README.md`.
  Product/design requirements are in `MASTER_IMPLEMENTATION_SPEC.md` and
  `Personal Management Platform — Complete LLM Implementation Handoff.md`.
  Those two handoff files are currently identical; the implementation may also
  contain features not documented there.
- Release prerequisites and known limitations are tracked in
  `RELEASE_CHECKLIST.md`.

## Critical security and data constraints

- **There is no user authentication or login.** The app is designed for a
  single trusted user and currently binds to loopback for local use. Do not
  expose it directly to the public internet or bind it to a public interface
  until authentication and strict access controls are implemented and tested.
- Existing browser Origin and Fetch Metadata checks are useful protections, but
  they are not authentication and should not be treated as a substitute for
  network restrictions or CSRF defenses appropriate to the final hosting setup.
- The app can store sensitive personal records and encrypted calendar tokens.
  Keep `.env`, the database, backups, and integration credentials private.
  `APP_SECRET_KEY` must be a unique secret and remain stable after calendar
  tokens are stored; changing it can make those tokens unreadable.
- Persistent storage and backups are essential. A deployment that stores its
  SQLite database only on an ephemeral filesystem is not suitable for real
  personal data. Test restoration from backup/archive before relying on it.
- Apply database migrations during controlled updates and take a verified
  backup before upgrading an existing installation.
- The user wants an update workflow where work is done in this engine
  repository and then deployed. This repository currently has no tracked files
  or initial commit according to the observed Git status; all project files
  were untracked. Before relying on Git-based deployment, inspect the current
  status again, preserve the existing files, establish a private repository,
  and make an intentional initial commit. Never publish `.env`, local database
  files, or other private data.

## Hosting options discussed

### 1. Windows PC plus private Tailscale access — recommended starting point

- No hosting fee; SQLite and application data remain on the user's own
  computer.
- Tailscale can provide private reachability from the user's other devices
  without making the app a public internet service.
- The Windows machine must remain powered on, awake, connected, and maintained.
- Updates can be made in this workspace, then applied by backing up data,
  pulling/copying the approved changes to the running installation, running
  migrations, and restarting the app.
- Keep the app bound to loopback behind an explicitly configured private access
  mechanism unless the security design is deliberately changed. Confirm the
  network path and browser behavior before assuming a loopback-only service is
  reachable from other devices.
- The user has not yet approved this option. Verify current Tailscale plan,
  device limits, and setup requirements before giving current pricing claims.

### 2. Oracle Cloud Always Free VM — possible always-on cloud option

- Oracle advertises Always Free resources that may remain available after a
  free-trial period, subject to eligibility, resource limits, region capacity,
  and account terms. Signup may require card/identity verification.
- This is a general-purpose VM, so the operator takes responsibility for Linux
  maintenance, firewalling, persistent storage, backups, deployment, and
  recovery. It is not automatically low-maintenance.
- Do not treat a public VM as safe for this application until authentication
  and access controls are in place. Private VPN access or equivalent network
  restrictions are preferable while login is absent.
- Verify Oracle's current Always Free terms, eligible shapes, region capacity,
  signup requirements, and account policies before recommending or deploying.

### 3. AWS free-plan credits — temporary experiment

- At the time this option was discussed, AWS advertised up to $200 of credits
  over six months for new free-plan accounts. The free plan was described as
  time/credit limited rather than a permanent free VPS.
- Could be used for a temporary cloud-hosting experiment, but should not be
  presented as a permanent home for this app or its database.
- Verify current AWS free-plan terms, credit duration, account closure behavior,
  and any resource charges before use.

### 4. Render free web service — demo/preview only

- Render's official free-tier documentation states that free web services spin
  down after 15 minutes without inbound traffic and can take about a minute to
  start again.
- Its web-service filesystem is ephemeral; local SQLite data and other
  filesystem changes can be lost on restarts, deploys, or spin-down. Do not
  place the only copy of personal data there.
- Render's free Postgres database is limited and expires 30 days after creation;
  after the grace period, it is deleted if not upgraded.
- Therefore this can be useful for a disposable preview/demo, not as-is for a
  dependable personal-data deployment. Any alternative persistent database
  needs compatibility checks, security review, backups, and cost review.
- Verify current Render limits and pricing before use.

### 5. Paid VPS or managed hosting — most reliable general cloud direction

- A modest paid VPS or managed platform can provide persistent storage and
  predictable uptime, but incurs an ongoing cost.
- A private Git remote and deployment automation can make updates from this
  repository easier. Use a deployment workflow with explicit tests, backups,
  migration handling, health checks, and rollback instructions.
- Before a public deployment, implement and test authentication, secure
  production configuration, TLS, trusted proxy handling if applicable,
  persistent storage, automated backups, restore procedures, and monitoring.
- Compare current provider pricing, region, storage, backups, network controls,
  and operational burden before choosing.

## Recommendation and open decision

For free, private, low-maintenance personal access, the recommended first step
is to keep the application and SQLite data on the Windows PC and use a private
network access solution such as Tailscale. The trade-off is that access depends
on that PC being on and online.

If continuous cloud availability is more important than keeping setup simple,
investigate an Oracle Always Free VM, subject to current eligibility and capacity,
or choose a paid VPS for a more predictable service. Do not use Render's free
filesystem for the authoritative database. Keep AWS free-plan credits in the
temporary-experiment category.

**No option has been selected or approved yet.** Ask the user to choose between
private Windows-hosted access, a cloud VM (free-tier subject to verification),
or a paid VPS/managed host before making provider-specific deployment changes.

## Suggested next steps for the next LLM

1. Re-read this file, `README.md`, and `RELEASE_CHECKLIST.md`; inspect current
   code and Git status because this handoff can become stale.
2. Ask which hosting/access option the user wants and whether access is only
   from their devices or needs to be public.
3. If the app remains login-free, keep it on loopback/private networking and
   do not expose a public port or public URL.
4. For private Windows hosting, confirm the desired machine, private network
   setup, sleep/uptime expectations, backup destination, and update/restart
   procedure. Verify remote-device access end-to-end.
5. For cloud hosting, first close the authentication and production-hardening
   gaps and confirm persistent database storage, backup/restore, and cost
   behavior. Do not assume the present SQLite configuration is safe for
   multi-worker or multi-instance hosting.
6. Design an update path from a private Git remote or an explicit artifact
   transfer. Never deploy secrets or user database files as source artifacts.
7. Run the documented checks and tests, verify migrations against a backup or
   disposable copy, and test `/health`, `/ready`, login/access restrictions,
   restore, and rollback before calling deployment ready.

## Source links checked during initial discussion

These provider details were checked on 2026-10-13 and can change:

- Oracle Free Tier: <https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier.htm>
- AWS Free Tier: <https://aws.amazon.com/free/>
- Render free service limitations: <https://render.com/docs/free>

Re-check provider terms rather than relying on these notes for current pricing or
eligibility.
