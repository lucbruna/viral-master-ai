from pathlib import Path
import sqlite3

import pytest

from viral_master_ai.database import SCHEMA_VERSION, connect, create_project
from viral_master_ai.paths import ensure_app_dirs
from viral_master_ai.projects import (
    delete_project,
    get_project,
    list_archived_projects,
    list_projects,
    restore_project,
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

    assert version == SCHEMA_VERSION == 2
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


def test_project_crud_and_recoverable_delete(tmp_path: Path) -> None:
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
        listed = list_projects(connection)
        assert [project["id"] for project in listed] == [project_id]
        assert delete_project(connection, project_id)
        assert get_project(connection, project_id) is None
        assert list_projects(connection) == []
        assert restore_project(connection, project_id)
        assert get_project(connection, project_id)["name"] == "Episódio piloto"
        assert not restore_project(connection, project_id)


def test_update_preserves_unsupplied_metadata(tmp_path: Path) -> None:
    with connect(tmp_path / "app.sqlite3") as connection:
        project_id = create_project(connection, "Projeto", "Descrição original")
        update_project(connection, project_id, name="Novo nome")
        project = get_project(connection, project_id)
        assert project["name"] == "Novo nome"
        assert project["description"] == "Descrição original"
        assert project["status"] == "draft"
        update_project(connection, project_id, name="Outro nome", description="")
        assert get_project(connection, project_id)["description"] == ""


def test_project_update_validates_without_mutating(tmp_path: Path) -> None:
    with connect(tmp_path / "app.sqlite3") as connection:
        project_id = create_project(connection, "Projeto", "Preservar")
        before = get_project(connection, project_id)
        with pytest.raises(ValueError, match="cannot be empty"):
            update_project(connection, project_id, name=" ")
        with pytest.raises(ValueError, match="Invalid project status"):
            update_project(connection, project_id, name="Projeto", status="unknown")
        assert get_project(connection, project_id) == before


def test_project_queries_support_default_sqlite_row_factory(tmp_path: Path) -> None:
    db_path = tmp_path / "app.sqlite3"
    with connect(db_path) as configured:
        project_id = create_project(configured, "Projeto")
    connection = sqlite3.connect(db_path)
    try:
        assert connection.row_factory is None
        assert get_project(connection, project_id)["name"] == "Projeto"
        assert list_projects(connection)[0]["id"] == project_id
    finally:
        connection.close()


def test_project_operations_do_not_commit_callers_transaction(tmp_path: Path) -> None:
    with connect(tmp_path / "app.sqlite3") as connection:
        project_id = create_project(connection, "Projeto")
        connection.commit()
        connection.execute("CREATE TABLE transaction_probe (value TEXT)")
        connection.execute("INSERT INTO transaction_probe(value) VALUES ('pending')")
        update_project(connection, project_id, name="Renomeado")
        connection.rollback()
        assert get_project(connection, project_id)["name"] == "Projeto"
        assert connection.execute("SELECT COUNT(*) FROM transaction_probe").fetchone()[0] == 0


def test_project_order_uses_subsecond_update_timestamp(tmp_path: Path) -> None:
    with connect(tmp_path / "app.sqlite3") as connection:
        first_id = create_project(connection, "Primeiro")
        second_id = create_project(connection, "Segundo")
        update_project(connection, first_id, name="Primeiro atualizado")
        ordered = list_projects(connection)
        assert ordered[0]["id"] == first_id
        assert "." in ordered[0]["updated_at"]


def test_delete_does_not_commit_callers_transaction(tmp_path: Path) -> None:
    with connect(tmp_path / "app.sqlite3") as connection:
        project_id = create_project(connection, "Projeto")
        connection.commit()
        delete_project(connection, project_id)
        connection.rollback()
        assert get_project(connection, project_id) is not None


def test_schema_v1_database_migrates_to_v2(tmp_path: Path) -> None:
    db_path = tmp_path / "legacy.sqlite3"
    connection = sqlite3.connect(db_path)
    try:
        connection.execute("CREATE TABLE schema_version (version INTEGER NOT NULL)")
        connection.execute("INSERT INTO schema_version(version) VALUES (1)")
        connection.execute(
            """CREATE TABLE projects (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                description TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'draft',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )"""
        )
        connection.execute(
            "INSERT INTO projects(name, description) VALUES ('Legado', 'Preservar')"
        )
        connection.commit()
        from viral_master_ai.database import migrate
        migrate(connection)
        version = connection.execute(
            "SELECT version FROM schema_version"
        ).fetchone()[0]
        project = connection.execute(
            "SELECT name, description, deleted_at FROM projects"
        ).fetchone()
        assert version == 2
        assert project == ("Legado", "Preservar", None)
    finally:
        connection.close()


def test_project_listing_is_paginated(tmp_path: Path) -> None:
    with connect(tmp_path / "app.sqlite3") as connection:
        ids = [create_project(connection, f"Projeto {index}") for index in range(5)]
        first_page = list_projects(connection, limit=2, offset=0)
        second_page = list_projects(connection, limit=2, offset=2)
        last_page = list_projects(connection, limit=2, offset=4)
        assert len(first_page) == 2
        assert len(second_page) == 2
        assert len(last_page) == 1
        assert len({row["id"] for row in first_page + second_page + last_page}) == 5
        with pytest.raises(ValueError, match="pagination"):
            list_projects(connection, limit=0)



def test_archived_project_listing_is_paginated_and_restorable(tmp_path: Path) -> None:
    with connect(tmp_path / "app.sqlite3") as connection:
        active_id = create_project(connection, "Ativo")
        archived_ids = [
            create_project(connection, f"Arquivado {index}") for index in range(3)
        ]
        for project_id in archived_ids:
            assert delete_project(connection, project_id)

        archived = list_archived_projects(connection, limit=2, offset=0)
        archived_next = list_archived_projects(connection, limit=2, offset=2)
        assert len(archived) == 2
        assert len(archived_next) == 1
        assert {row["id"] for row in archived + archived_next} == set(archived_ids)
        assert [row["id"] for row in list_projects(connection)] == [active_id]
        assert restore_project(connection, archived_ids[0])
        assert archived_ids[0] not in {
            row["id"] for row in list_archived_projects(connection)
        }
        assert archived_ids[0] in {
            row["id"] for row in list_projects(connection)
        }
