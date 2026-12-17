from __future__ import annotations

import subprocess

import pytest

from bamdeploy import database_migrate
from bamdeploy.database_migrate import MigrationError, migrate_postgresql_with_backup


def _inputs(tmp_path):
    sql = tmp_path / "001_add_column.sql"
    sql.write_text("ALTER TABLE customers ADD COLUMN note text;")
    backup = tmp_path / "before.dump"
    return sql, backup


def test_migration_dry_run_does_not_connect_or_write(tmp_path, monkeypatch):
    sql, backup = _inputs(tmp_path)
    monkeypatch.setattr(database_migrate, "backup_postgresql", lambda *a, **k: pytest.fail("backup called"))
    result = migrate_postgresql_with_backup(
        sql, backup, host="127.0.0.1", username="app", database="appdb",
    )
    assert result["mode"] == "postgresql-migration-dry-run"
    assert not backup.exists()


def test_migration_requires_explicit_approval(tmp_path):
    sql, backup = _inputs(tmp_path)
    with pytest.raises(MigrationError, match="approve-migration"):
        migrate_postgresql_with_backup(
            sql, backup, host="127.0.0.1", username="app", database="appdb",
            apply=True,
        )


@pytest.mark.parametrize("sql_text", [
    "\\! rm -rf /",
    "BEGIN; SELECT 1; COMMIT;",
    "DROP DATABASE appdb;",
    "VACUUM;",
    "CREATE INDEX CONCURRENTLY idx ON t(id);",
])
def test_migration_rejects_nontransactional_or_psql_commands(tmp_path, sql_text):
    sql, backup = _inputs(tmp_path)
    sql.write_text(sql_text)
    with pytest.raises(MigrationError, match="contains"):
        migrate_postgresql_with_backup(
            sql, backup, host="127.0.0.1", username="app", database="appdb",
        )


def test_migration_creates_and_verifies_backup_before_psql(tmp_path, monkeypatch):
    sql, backup = _inputs(tmp_path)
    events = []
    monkeypatch.setattr(database_migrate.shutil, "which", lambda name: "/usr/bin/psql")
    monkeypatch.setattr(database_migrate, "backup_postgresql", lambda *a, **k: events.append("backup") or {"backup": str(backup)})
    monkeypatch.setattr(database_migrate, "verify_postgresql_backup", lambda *a, **k: events.append("verify") or {"valid": True})
    def run(command, **kwargs):
        events.append("migrate")
        assert "--single-transaction" in command
        assert "--set=ON_ERROR_STOP=1" in command
        return subprocess.CompletedProcess(command, 0, "ok", "")
    monkeypatch.setattr(database_migrate.subprocess, "run", run)
    result = migrate_postgresql_with_backup(
        sql, backup, host="127.0.0.1", username="app", database="appdb",
        apply=True, approve_migration=True,
    )
    assert events == ["backup", "verify", "migrate"]
    assert result["migration_status"] == "success"


def test_migration_stops_when_backup_verification_fails(tmp_path, monkeypatch):
    sql, backup = _inputs(tmp_path)
    events = []
    monkeypatch.setattr(database_migrate.shutil, "which", lambda name: "/usr/bin/psql")
    monkeypatch.setattr(database_migrate, "backup_postgresql", lambda *a, **k: events.append("backup") or {})
    monkeypatch.setattr(database_migrate, "verify_postgresql_backup", lambda *a, **k: {"valid": False})
    monkeypatch.setattr(database_migrate.subprocess, "run", lambda *a, **k: pytest.fail("migration executed"))
    with pytest.raises(MigrationError, match="verification failed"):
        migrate_postgresql_with_backup(
            sql, backup, host="127.0.0.1", username="app", database="appdb",
            apply=True, approve_migration=True,
        )
    assert events == ["backup"]
