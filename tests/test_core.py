from pathlib import Path

import pytest

from viral_master_ai.database import connect, create_project
from viral_master_ai.paths import ensure_app_dirs
from viral_master_ai.projects import (
    delete_project,
    get_project,
    list_projects,
    update_project,
)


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


def test_project_crud_operations(tmp_path: Path) -> None:
    with connect(tmp_path / "app.sqlite3") as connection:
        project_id = create_project(connection, "Rascunho", "Primeira versão")
        assert get_project(connection, project_id)["name"] == "Rascunho"
        assert update_project(
            connection,
            project_id,
            name="  Episódio piloto ",
            description="  roteiro inicial ",
            status="in_progress",
        )
        updated = get_project(connection, project_id)
        assert updated["name"] == "Episódio piloto"
        assert updated["description"] == "roteiro inicial"
        assert updated["status"] == "in_progress"
        assert len(list_projects(connection)) == 1
        assert delete_project(connection, project_id)
        assert get_project(connection, project_id) is None
        assert not delete_project(connection, project_id)


def test_project_update_validates_name_and_status(tmp_path: Path) -> None:
    with connect(tmp_path / "app.sqlite3") as connection:
        project_id = create_project(connection, "Projeto")
        with pytest.raises(ValueError, match="cannot be empty"):
            update_project(connection, project_id, name=" ")
        with pytest.raises(ValueError, match="Invalid project status"):
            update_project(
                connection, project_id, name="Projeto", status="unknown"
            )
