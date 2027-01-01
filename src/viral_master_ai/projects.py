"""Project management operations backed by SQLite.

These functions participate in the caller's transaction. The caller is
responsible for commit/rollback (for example, with a connection context).
"""

from __future__ import annotations

import sqlite3
from typing import Any

VALID_STATUSES = {"draft", "in_progress", "completed", "archived"}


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
    name: str,
    description: str | None = None,
    status: str | None = None,
) -> bool:
    """Update only supplied fields without committing the caller's transaction."""
    clean_name = name.strip()
    if not clean_name:
        raise ValueError("Project name cannot be empty.")
    if status is not None and status not in VALID_STATUSES:
        raise ValueError(f"Invalid project status: {status}")

    assignments = ["name = ?", "updated_at = strftime('%Y-%m-%d %H:%M:%f', 'now')"]
    values: list[object] = [clean_name]
    if description is not None:
        assignments.append("description = ?")
        values.append(description.strip())
    if status is not None:
        assignments.append("status = ?")
        values.append(status)
    values.append(project_id)

    cursor = connection.execute(
        f"UPDATE projects SET {', '.join(assignments)} "
        "WHERE id = ? AND deleted_at IS NULL",
        values,
    )
    return cursor.rowcount == 1


def delete_project(connection: sqlite3.Connection, project_id: int) -> bool:
    """Soft-delete a project so it can be restored later."""
    cursor = connection.execute(
        """UPDATE projects
           SET deleted_at = strftime('%Y-%m-%d %H:%M:%f', 'now')
           WHERE id = ? AND deleted_at IS NULL""",
        (project_id,),
    )
    return cursor.rowcount == 1


def restore_project(connection: sqlite3.Connection, project_id: int) -> bool:
    """Restore a soft-deleted project."""
    cursor = connection.execute(
        """UPDATE projects
           SET deleted_at = NULL,
               updated_at = strftime('%Y-%m-%d %H:%M:%f', 'now')
           WHERE id = ? AND deleted_at IS NOT NULL""",
        (project_id,),
    )
    return cursor.rowcount == 1
