"""Versioned single-user JSON archive for a fresh migrated database."""

from datetime import date, datetime, time

from sqlalchemy import Date, DateTime, Time, bindparam, func, insert, select, update
from sqlalchemy.orm import Session

from app.db import Base

VERSION = 2
MAX_ARCHIVE_BYTES = 25 * 1024 * 1024
REDACT = {
    "integration_accounts": {"encrypted_token": None, "status": "disconnected"},
    "google_calendars": {"sync_token": None},
    "outlook_calendars": {"delta_link": None},
}


def export_archive(session: Session) -> dict:
    users = session.execute(select(Base.metadata.tables["users"])).mappings().all()
    if len(users) != 1 or users[0]["username"] != "local":
        raise ValueError("Archive requires a single local user")
    tables = {}
    for table in Base.metadata.sorted_tables:
        rows = []
        for row in session.execute(select(table)).mappings():
            values = dict(row)
            values.update(REDACT.get(table.name, {}))
            rows.append(
                {
                    key: value.isoformat()
                    if isinstance(value, (date, datetime, time))
                    else value
                    for key, value in values.items()
                }
            )
        tables[table.name] = rows
    return {"format": "personal-manager-archive", "version": VERSION, "tables": tables}


def import_archive(session: Session, archive: dict) -> dict[str, int]:
    tables = Base.metadata.sorted_tables
    expected = {table.name for table in tables}
    archive_tables = archive.get("tables") if isinstance(archive, dict) else None
    if (
        isinstance(archive, dict)
        and archive.get("version") == 1
        and isinstance(archive_tables, dict)
        and set(archive_tables) == expected - {"task_lists"}
    ):
        archive_tables = {
            name: [dict(row) for row in rows] for name, rows in archive_tables.items()
        }
        archive_tables["task_lists"] = []
        for row in archive_tables["tasks"]:
            row.update(task_list_id=None, pinned=False, accent_color=None)
        for row in archive_tables["events"]:
            row.update(project_id=None)
        for row in archive_tables["tags"]:
            row.update(accent_color=None)
        archive = {**archive, "version": VERSION, "tables": archive_tables}
    if (
        not isinstance(archive, dict)
        or archive.get("format") != "personal-manager-archive"
        or archive.get("version") != VERSION
        or not isinstance(archive.get("tables"), dict)
        or set(archive["tables"]) != expected
    ):
        raise ValueError("Unsupported archive format or schema")
    if any(
        session.scalar(select(func.count()).select_from(table))
        for table in tables
        if table.name != "users"
    ):
        raise ValueError("Import requires a fresh, empty migrated database")
    users = archive["tables"]["users"]
    if (
        not isinstance(users, list)
        or len(users) != 1
        or not isinstance(users[0], dict)
        or users[0].get("username") != "local"
    ):
        raise ValueError("Archive must contain one local user")
    counts = {}
    try:
        connection = session.connection()
        postgres = connection.dialect.name == "postgresql"
        if connection.dialect.name == "sqlite":
            connection.exec_driver_sql("PRAGMA defer_foreign_keys=ON")
        for table in tables:
            rows = archive["tables"][table.name]
            if not isinstance(rows, list) or len(rows) > 100000:
                raise ValueError(f"Invalid {table.name} rows")
            columns = {column.name: column for column in table.columns}
            converted = []
            for row in rows:
                if not isinstance(row, dict) or set(row) != set(columns):
                    raise ValueError(f"Invalid {table.name} columns")
                values = {}
                for key, value in row.items():
                    kind = columns[key].type
                    if value is not None and isinstance(kind, DateTime):
                        value = datetime.fromisoformat(value)
                    elif value is not None and isinstance(kind, Date):
                        value = date.fromisoformat(value)
                    elif value is not None and isinstance(kind, Time):
                        value = time.fromisoformat(value)
                    values[key] = value
                values.update(REDACT.get(table.name, {}))
                converted.append(values)
            if table.name == "users":
                existing = session.scalar(select(table.c.id))
                if existing is None or existing != converted[0]["id"]:
                    raise ValueError("Archive user does not match local user")
                session.execute(
                    update(table).where(table.c.id == existing).values(**converted[0])
                )
            elif converted:
                parents = []
                if postgres and table.name == "tasks":
                    for row in converted:
                        if row["parent_task_id"] is not None:
                            parents.append(
                                {
                                    "task_id": row["id"],
                                    "parent_id": row["parent_task_id"],
                                }
                            )
                            row["parent_task_id"] = None
                session.execute(insert(table), converted)
                if parents:
                    session.execute(
                        update(table)
                        .where(table.c.id == bindparam("task_id"))
                        .values(parent_task_id=bindparam("parent_id")),
                        parents,
                    )
                if postgres and "id" in table.c:
                    sequence = session.scalar(
                        select(func.pg_get_serial_sequence(table.name, "id"))
                    )
                    if sequence:
                        session.execute(
                            select(func.setval(sequence, func.max(table.c.id)))
                        )
            counts[table.name] = len(converted)
        session.commit()
    except Exception:
        session.rollback()
        raise
    return counts
