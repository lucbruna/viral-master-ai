from pathlib import Path

import pytest

from viral_master_ai.database import connect, create_project
from viral_master_ai.paths import ensure_app_dirs


def test_ensure_app_dirs_creates_expected_directories(tmp_path: Path) -> None:
    paths = ensure_app_dirs(tmp_path / "app")
    assert set(paths) == {"root", "database", "projects", "logs", "cache"}
    assert all(path.is_dir() for path in paths.values())


def test_database_migrates_and_persists_projects(tmp_path: Path) -> None:
    db_path = tmp_path / "database" / "app.sqlite3"
    with connect(db_path) as connection:
        version = connection.execute(
            "SELECT version FROM schema_version"
        ).fetchone()["version"]
        project_id = create_project(connection, "  Projeto piloto  ", "Teste")
        row = connection.execute(
            "SELECT name, description, status FROM projects WHERE id = ?",
            (project_id,),
        ).fetchone()

    assert version == 1
    assert dict(row) == {
        "name": "Projeto piloto",
        "description": "Teste",
        "status": "draft",
    }

    with connect(db_path) as connection:
        count = connection.execute("SELECT COUNT(*) FROM projects").fetchone()[0]
    assert count == 1


def test_create_project_rejects_blank_name(tmp_path: Path) -> None:
    with connect(tmp_path / "app.sqlite3") as connection:
        with pytest.raises(ValueError, match="cannot be empty"):
            create_project(connection, "   ")
