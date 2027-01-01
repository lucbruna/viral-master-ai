"""Application startup entry point."""

from __future__ import annotations

from .database import connect
from .paths import ensure_app_dirs


def initialize() -> dict[str, object]:
    """Prepare writable directories and initialize the local database."""
    paths = ensure_app_dirs()
    database_path = paths["database"] / "viral_master_ai.sqlite3"
    with connect(database_path) as connection:
        version = connection.execute(
            "SELECT version FROM schema_version LIMIT 1"
        ).fetchone()["version"]
    return {"paths": paths, "database": database_path, "schema_version": version}


def main() -> int:
    state = initialize()
    print("VIRAL MASTER AI core initialized.")
    print(f"Data directory: {state['paths']['root']}")
    print(f"Database: {state['database']}")
    print(f"Schema version: {state['schema_version']}")
    return 0
