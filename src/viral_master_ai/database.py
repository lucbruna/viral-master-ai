"""SQLite persistence and schema migrations."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path


SCHEMA_VERSION = 2


def connect(database_path: Path) -> sqlite3.Connection:
    """Open a configured SQLite connection and apply migrations."""
    database_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(database_path, timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA busy_timeout = 10000")
    migrate(connection)
    return connection


def _read_schema_version(connection: sqlite3.Connection) -> int:
    """Read the schema version without acquiring a write lock."""
    table = connection.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' "
        "AND name = 'schema_version'"
    ).fetchone()
    if table is None:
        return 0
    row = connection.execute(
        "SELECT version FROM schema_version LIMIT 1"
    ).fetchone()
    return int(row[0]) if row else 0


def migrate(connection: sqlite3.Connection) -> None:
    """Migrate only when needed, serializing and rechecking outdated schemas."""
    current = _read_schema_version(connection)
    if current > SCHEMA_VERSION:
        raise RuntimeError(
            f"Database schema {current} is newer than supported "
            f"version {SCHEMA_VERSION}."
        )
    if current == SCHEMA_VERSION:
        return

    # The common startup path for an up-to-date database is read-only and
    # must not wait behind an unrelated project-writing transaction.
    if not connection.in_transaction:
        connection.execute("BEGIN IMMEDIATE")

    try:
        connection.execute(
            "CREATE TABLE IF NOT EXISTS schema_version "
            "(version INTEGER NOT NULL)"
        )
        # Another process may have completed the migration while this
        # connection waited for the write lock; always re-read under the lock.
        row = connection.execute(
            "SELECT version FROM schema_version LIMIT 1"
        ).fetchone()
        current = int(row[0]) if row else 0

        if current > SCHEMA_VERSION:
            raise RuntimeError(
                f"Database schema {current} is newer than supported "
                f"version {SCHEMA_VERSION}."
            )

        if current < 1:
            connection.execute(
                """CREATE TABLE IF NOT EXISTS projects (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL CHECK(length(trim(name)) > 0),
                    description TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'draft',
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )"""
            )
            connection.execute(
                """CREATE TABLE IF NOT EXISTS app_settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )"""
            )
            connection.execute(
                """CREATE TABLE IF NOT EXISTS application_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    level TEXT NOT NULL,
                    event TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )"""
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_projects_updated "
                "ON projects(updated_at)"
            )
            connection.execute("DELETE FROM schema_version")
            connection.execute(
                "INSERT INTO schema_version(version) VALUES (1)"
            )
            current = 1

        if current < 2:
            columns = {
                item[1]
                for item in connection.execute("PRAGMA table_info(projects)")
            }
            if "deleted_at" not in columns:
                connection.execute(
                    "ALTER TABLE projects ADD COLUMN deleted_at TEXT"
                )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_projects_active "
                "ON projects(deleted_at, updated_at)"
            )
            connection.execute("UPDATE schema_version SET version = 2")

        connection.commit()
    except Exception:
        connection.rollback()
        raise


def next_project_timestamp(connection: sqlite3.Connection) -> str:
    """Allocate a monotonic UTC timestamp while holding SQLite's write lock."""
    if not connection.in_transaction:
        connection.execute("BEGIN IMMEDIATE")
    else:
        # Upgrade an existing caller transaction to a writer before reading MAX.
        # This no-op update serializes timestamp allocation with the project write
        # that immediately follows, preventing two connections from choosing
        # the same max + 1µs value when the wall clock is behind.
        connection.execute(
            "UPDATE projects SET updated_at = updated_at "
            "WHERE id = (SELECT MIN(id) FROM projects)"
        )
    now = datetime.now(timezone.utc)
    latest = connection.execute(
        "SELECT MAX(updated_at) FROM projects"
    ).fetchone()[0]
    if latest:
        latest_time = datetime.fromisoformat(latest)
        if latest_time.tzinfo is None:
            latest_time = latest_time.replace(tzinfo=timezone.utc)
        if now <= latest_time:
            now = latest_time + timedelta(microseconds=1)
    return now.isoformat(timespec="microseconds")


def create_project(
    connection: sqlite3.Connection,
    name: str,
    description: str = "",
) -> int:
    """Create a project and return its database ID.

    The caller owns the transaction and must commit or roll it back.
    """
    clean_name = name.strip()
    if not clean_name:
        raise ValueError("Project name cannot be empty.")
    timestamp = next_project_timestamp(connection)
    cursor = connection.execute(
        """INSERT INTO projects(name, description, created_at, updated_at)
           VALUES (?, ?, ?, ?)""",
        (clean_name, description.strip(), timestamp, timestamp),
    )
    return int(cursor.lastrowid)
