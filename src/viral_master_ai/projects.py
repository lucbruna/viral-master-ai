"""Project management operations backed by SQLite."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone

from viral_master_ai.database import next_project_timestamp
from typing import Any

VALID_STATUSES = {"draft", "in_progress", "completed", "archived"}


def _now(connection: sqlite3.Connection) -> str:
    """Return one consistent, sortable UTC timestamp with microsecond precision."""
    return next_project_timestamp(connection)


def _rows_as_dicts(cursor: sqlite3.Cursor) -> list[dict[str, Any]]:
    columns = [column[0] for column in cursor.description or ()]
    return [dict(zip(columns, row)) for row in cursor.fetchall()]


def list_projects(connection: sqlite3.Connection) -> list[dict[str, Any]]:
    """Return active projects ordered by most recently updated."""
    cursor = connection.execute(
        """SELECT id, name, description, status, created_at, updated_at
           FROM projects WHERE deleted_at IS NULL
           ORDER BY updated_at DESC, id DESC"""
    )
    return _rows_as_dicts(cursor)


def get_project(
    connection: sqlite3.Connection, project_id: int
) -> dict[str, Any] | None:
    """Return one active project, or None when it does not exist."""
    cursor = connection.execute(
        """SELECT id, name, description, status, created_at, updated_at
           FROM projects WHERE id = ? AND deleted_at IS NULL""",
        (project_id,),
    )
    rows = _rows_as_dicts(cursor)
    return rows[0] if rows else None


def update_project(
    connection: sqlite3.Connection,
    project_id: int,
    *,
    name: str | None = None,
    description: str | None = None,
    status: str | None = None,
) -> bool:
    """Patch only supplied fields without committing the caller's transaction."""
    if name is not None and not name.strip():
        raise ValueError("Project name cannot be empty.")
    if status is not None and status not in VALID_STATUSES:
        raise ValueError(f"Invalid project status: {status}")
    if name is None and description is None and status is None:
        return get_project(connection, project_id) is not None

    cursor = connection.execute(
        """UPDATE projects
           SET name = CASE WHEN ? THEN ? ELSE name END,
               description = CASE WHEN ? THEN ? ELSE description END,
               status = CASE WHEN ? THEN ? ELSE status END,
               updated_at = ?
           WHERE id = ? AND deleted_at IS NULL""",
        (
            name is not None,
            name.strip() if name is not None else None,
            description is not None,
            description.strip() if description is not None else None,
            status is not None,
            status,
            _now(connection),
            project_id,
        ),
    )
    return cursor.rowcount == 1


def delete_project(connection: sqlite3.Connection, project_id: int) -> bool:
    """Soft-delete a project so it can be restored later."""
    cursor = connection.execute(
        """UPDATE projects
           SET deleted_at = ?
           WHERE id = ? AND deleted_at IS NULL""",
        (_now(connection), project_id),
    )
    return cursor.rowcount == 1


def restore_project(connection: sqlite3.Connection, project_id: int) -> bool:
    """Restore a soft-deleted project."""
    cursor = connection.execute(
        """UPDATE projects
           SET deleted_at = NULL, updated_at = ?
           WHERE id = ? AND deleted_at IS NOT NULL""",
        (_now(connection), project_id),
    )
    return cursor.rowcount == 1
