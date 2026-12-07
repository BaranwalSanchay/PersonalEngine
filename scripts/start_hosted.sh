#!/bin/sh
set -eu

: "${DATABASE_URL:?Set a persistent database URL}"
: "${HOSTED_ACCESS_PASSWORD:?Set the Engine sign-in password}"
: "${APP_SECRET_KEY:?Set the Engine application secret}"

DATABASE_URL="${MIGRATION_DATABASE_URL:-$DATABASE_URL}" python -m alembic upgrade head
exec python -m uvicorn app.main:app --host 0.0.0.0 --port "$PORT" --forwarded-allow-ips '*'
