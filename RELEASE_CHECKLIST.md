# Release checklist

## Verified locally on 2026-10-08

- [x] Fresh SQLite migrations and app startup
- [x] Full pytest suite, Ruff, and Alembic model check
- [x] Headless Edge page smoke on a disposable migrated database
- [x] Archive export and import round trip on an empty database
- [x] Cross-origin write rejection and HTML escaping of analytics content
- [x] Optional voice, Telegram, Google, and Outlook disabled by default
- [x] OAuth connection cookies are short-lived, HttpOnly, SameSite=Lax, and Secure for HTTPS redirect URIs
- [x] Calendar tokens are encrypted at rest and excluded from JSON archives
- [x] Temporary voice audio is removed after transcription or failure

## Before use outside localhost

- [ ] Add user authentication and strict network access controls. This app is single-user and has no login.
- [ ] Add a per-form or header CSRF token if hosting through an origin where browser Origin/Fetch Metadata headers are unavailable or altered.
- [ ] Verify live Google, Outlook, and Telegram delivery with accounts and test provider outages in that environment.
- [ ] Verify offline PWA capture and replay in each supported browser and device.
- [ ] Restore a JSON archive into a fresh migrated installation and verify important records and relationships.
- [ ] Back up the SQLite database and `.env` secret securely before upgrades.
- [ ] Review the current dependency versions and update them before a public release.

Stage 17 Ollama remains intentionally deferred. `ENABLE_OLLAMA=false` is the default.
