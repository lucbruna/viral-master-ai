from pathlib import Path
import sqlite3

import pytest

from viral_master_ai.database import SCHEMA_VERSION, connect, create_project
from viral_master_ai.paths import ensure_app_dirs
from viral_master_ai.projects import (
    delete_project,
    get_project,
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


def test_project_updates_can_change_only_description_or_status(tmp_path: Path) -> None:
    with connect(tmp_path / "app.sqlite3") as connection:
        project_id = create_project(connection, "Nome preservado", "Descrição inicial")
        assert update_project(connection, project_id, status="completed")
        project = get_project(connection, project_id)
        assert project["name"] == "Nome preservado"
        assert project["description"] == "Descrição inicial"
        assert project["status"] == "completed"

        assert update_project(connection, project_id, description="Nova descrição")
        project = get_project(connection, project_id)
        assert project["name"] == "Nome preservado"
        assert project["description"] == "Nova descrição"
        assert project["status"] == "completed"


def test_migration_creates_version_table_after_acquiring_write_lock(
    tmp_path: Path,
) -> None:
    connection = sqlite3.connect(tmp_path / "ordered.sqlite3")
    statements: list[str] = []
    connection.set_trace_callback(statements.append)
    try:
        from viral_master_ai.database import migrate

        migrate(connection)
        begin_index = next(
            index for index, statement in enumerate(statements)
            if statement.upper().startswith("BEGIN IMMEDIATE")
        )
        create_index = next(
            index for index, statement in enumerate(statements)
            if "CREATE TABLE IF NOT EXISTS schema_version" in statement
        )
        assert begin_index < create_index
    finally:
        connection.close()


def test_project_timestamps_are_monotonic_across_create_and_update(
    tmp_path: Path,
) -> None:
    with connect(tmp_path / "app.sqlite3") as connection:
        first_id = create_project(connection, "Primeiro")
        first_time = get_project(connection, first_id)["updated_at"]
        # Simulate a clock that has not advanced since the previous write.
        connection.execute(
            "UPDATE projects SET updated_at = ? WHERE id = ?",
            ("2099-01-01T00:00:00.000000+00:00", first_id),
        )
        second_id = create_project(connection, "Segundo")
        second_time = get_project(connection, second_id)["updated_at"]
        assert second_time > "2099-01-01T00:00:00.000000+00:00"
        update_project(connection, first_id, status="completed")
        updated_time = get_project(connection, first_id)["updated_at"]
        assert updated_time > second_time
        assert first_time < second_time



def test_timestamp_allocation_takes_write_lock_before_reading_max(
    tmp_path: Path,
) -> None:
    from viral_master_ai.database import next_project_timestamp

    with connect(tmp_path / "app.sqlite3") as connection:
        statements: list[str] = []
        connection.set_trace_callback(statements.append)
        timestamp = next_project_timestamp(connection)
        assert timestamp
        assert connection.in_transaction
        begin_index = next(
            index for index, statement in enumerate(statements)
            if statement.upper().startswith("BEGIN IMMEDIATE")
        )
        max_index = next(
            index for index, statement in enumerate(statements)
            if "SELECT MAX(updated_at) FROM projects" in statement
        )
        assert begin_index < max_index
        connection.rollback()


def test_timestamp_allocation_upgrades_existing_transaction_before_read(
    tmp_path: Path,
) -> None:
    from viral_master_ai.database import next_project_timestamp

    with connect(tmp_path / "app.sqlite3") as connection:
        connection.execute("UPDATE app_settings SET value = value WHERE 0")
        assert connection.in_transaction
        statements: list[str] = []
        connection.set_trace_callback(statements.append)
        next_project_timestamp(connection)
        lock_index = next(
            index for index, statement in enumerate(statements)
            if "UPDATE projects SET updated_at = updated_at" in statement
        )
        max_index = next(
            index for index, statement in enumerate(statements)
            if "SELECT MAX(updated_at) FROM projects" in statement
        )
        assert lock_index < max_index
        connection.rollback()

def test_current_schema_migration_does_not_acquire_write_lock(
    tmp_path: Path,
) -> None:
    from viral_master_ai.database import migrate

    with connect(tmp_path / "app.sqlite3") as connection:
        statements: list[str] = []
        connection.set_trace_callback(statements.append)
        migrate(connection)
        assert not any(
            statement.upper().startswith("BEGIN IMMEDIATE")
            for statement in statements
        )



def test_project_listing_supports_pagination_and_validates_arguments(
    tmp_path: Path,
) -> None:
    with connect(tmp_path / "app.sqlite3") as connection:
        ids = [create_project(connection, f"Projeto {index}") for index in range(3)]
        assert [p["id"] for p in list_projects(connection, limit=2, offset=0)] == ids[::-1][:2]
        assert [p["id"] for p in list_projects(connection, limit=2, offset=2)] == ids[::-1][2:]
        with pytest.raises(ValueError, match="limit >= 1"):
            list_projects(connection, limit=0)
        with pytest.raises(ValueError, match="offset >= 0"):
            list_projects(connection, offset=-1)


def test_archived_project_listing_is_paginated_and_restorable(
    tmp_path: Path,
) -> None:
    from viral_master_ai.projects import list_archived_projects

    with connect(tmp_path / "app.sqlite3") as connection:
        ids = [create_project(connection, f"Arquivado {index}") for index in range(3)]
        for project_id in ids:
            assert delete_project(connection, project_id)
        page = list_archived_projects(connection, limit=2)
        assert len(page) == 2
        assert {item["id"] for item in page}.issubset(set(ids))
        assert list_archived_projects(connection, limit=2, offset=2)[0]["id"] in ids
        assert restore_project(connection, page[0]["id"])
        assert page[0]["id"] in [item["id"] for item in list_projects(connection)]
