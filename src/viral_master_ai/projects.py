"""Project management operations backed by SQLite."""

from __future__ import annotations

import sqlite3
from typing import Any

VALID_STATUSES = {"draft", "in_progress", "completed", "archived"}


def list_projects(connection: sqlite3.Connection) -> list[dict[str, Any]]:
    """Return projects ordered by most recently updated."""
    rows = connection.execute(
        """SELECT id, name, description, status, created_at, updated_at
           FROM projects ORDER BY updated_at DESC, id DESC"""
    ).fetchall()
    return [dict(row) for row in rows]


def get_project(connection: sqlite3.Connection, project_id: int) -> dict[str, Any] | None:
    """Return one project, or None when it does not exist."""
    row = connection.execute(
        """SELECT id, name, description, status, created_at, updated_at
           FROM projects WHERE id = ?""",
        (project_id,),
    ).fetchone()
    return dict(row) if row else None


def update_project(
    connection: sqlite3.Connection,
    project_id: int,
    *,
    name: str,
    description: str = "",
    status: str = "draft",
) -> bool:
    """Update a project. Return False when its ID does not exist."""
    clean_name = name.strip()
    if not clean_name:
        raise ValueError("Project name cannot be empty.")
    if status not in VALID_STATUSES:
        raise ValueError(f"Invalid project status: {status}")
    with connection:
        cursor = connection.execute(
            """UPDATE projects
               SET name = ?, description = ?, status = ?,
                   updated_at = CURRENT_TIMESTAMP
               WHERE id = ?""",
            (clean_name, description.strip(), status, project_id),
        )
    return cursor.rowcount == 1


def delete_project(connection: sqlite3.Connection, project_id: int) -> bool:
    """Delete a project. Return False when its ID does not exist."""
    with connection:
        cursor = connection.execute(
            "DELETE FROM projects WHERE id = ?", (project_id,)
        )
    return cursor.rowcount == 1
