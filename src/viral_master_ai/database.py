"""SQLite persistence and schema migrations."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path


SCHEMA_VERSION = 2


def connect(database_path: Path) -> sqlite3.Connection:
    """Open a configured SQLite connection and apply migrations."""
    database_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(database_path, timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA busy_timeout = 10000")
    connection.execute("PRAGMA journal_mode = WAL")
    migrate(connection)
    return connection


def migrate(connection: sqlite3.Connection) -> None:
    """Apply sequential schema migrations safely."""
    connection.execute(
        "CREATE TABLE IF NOT EXISTS schema_version "
        "(version INTEGER NOT NULL)"
    )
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
        with connection:
            connection.execute(
                """CREATE TABLE projects (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL CHECK(length(trim(name)) > 0),
                    description TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'draft',
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )"""
            )
            connection.execute(
                """CREATE TABLE app_settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )"""
            )
            connection.execute(
                """CREATE TABLE application_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    level TEXT NOT NULL,
                    event TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )"""
            )
            connection.execute(
                "CREATE INDEX idx_projects_updated ON projects(updated_at)"
            )
            connection.execute("DELETE FROM schema_version")
            connection.execute(
                "INSERT INTO schema_version(version) VALUES (1)"
            )

    if current < 2:
        with connection:
            connection.execute(
                "ALTER TABLE projects ADD COLUMN deleted_at TEXT"
            )
            connection.execute(
                "CREATE INDEX idx_projects_active ON projects(deleted_at, updated_at)"
            )
            connection.execute("UPDATE schema_version SET version = 2")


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
    timestamp = datetime.now(timezone.utc).isoformat(timespec="microseconds")
    cursor = connection.execute(
        """INSERT INTO projects(name, description, created_at, updated_at)
           VALUES (?, ?, ?, ?)""",
        (clean_name, description.strip(), timestamp, timestamp),
    )
    return int(cursor.lastrowid)
