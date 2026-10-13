"""Create a consistent, timestamped backup of the local SQLite database."""

import sqlite3
from datetime import datetime
from pathlib import Path

from sqlalchemy.engine import make_url

from app.config import get_settings


def main() -> None:
    url = make_url(get_settings().database_url)
    if (
        url.get_backend_name() != "sqlite"
        or not url.database
        or url.database == ":memory:"
    ):
        raise SystemExit("Local backup requires a file-backed SQLite DATABASE_URL")
    source = Path(url.database).resolve()
    if not source.is_file():
        print("No database exists yet; backup skipped.")
        return
    directory = Path("backups").resolve()
    directory.mkdir(parents=True, exist_ok=True)
    destination = directory / f"engine-{datetime.now():%Y%m%d-%H%M%S}.sqlite3"
    with sqlite3.connect(source) as original, sqlite3.connect(destination) as backup:
        original.backup(backup)
        integrity = backup.execute("PRAGMA integrity_check").fetchone()[0]
        if integrity != "ok":
            destination.unlink(missing_ok=True)
            raise RuntimeError(f"Backup integrity check failed: {integrity}")
    print(f"Database backup: {destination}")


if __name__ == "__main__":
    main()
