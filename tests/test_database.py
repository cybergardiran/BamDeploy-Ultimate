from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from bamdeploy.database import (
    DatabaseBackupError,
    backup_postgresql,
    restore_postgresql_to_new_database,
    verify_postgresql_backup,
)


def test_postgresql_backup_uses_fixed_args_and_restrictive_output(tmp_path, monkeypatch):
    commands = []

    def fake_run(command, **kwargs):
        commands.append((command, kwargs))
        output = Path(command[command.index("--file") + 1])
        output.write_bytes(b"custom-format-dump")
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr("bamdeploy.database.shutil.which", lambda name: "/usr/bin/" + name)
    monkeypatch.setattr("bamdeploy.database.subprocess.run", fake_run)
    target = tmp_path / "db.dump"
    result = backup_postgresql(target, host="127.0.0.1", username="backup-user", database="appdb")
    command, kwargs = commands[0]
    assert result["format"] == "postgresql-custom"
    assert target.read_bytes() == b"custom-format-dump"
    assert target.stat().st_mode & 0o777 == 0o600
    assert "--no-password" in command
    assert kwargs["shell"] is False
    assert kwargs["timeout"] == 1800
    assert "--password=supersecret" not in command


def test_postgresql_backup_refuses_password_injected_through_bad_fields(tmp_path):
    with pytest.raises(DatabaseBackupError, match="username"):
        backup_postgresql(tmp_path / "db.dump", host="localhost", username="", database="appdb")


def test_postgresql_backup_rejects_existing_output(tmp_path):
    target = tmp_path / "db.dump"
    target.write_bytes(b"keep")
    with pytest.raises(DatabaseBackupError, match="new absolute"):
        backup_postgresql(target, host="localhost", username="user", database="db")


def test_postgresql_backup_handles_command_failure_without_leaving_output(tmp_path, monkeypatch):
    monkeypatch.setattr("bamdeploy.database.shutil.which", lambda name: "/usr/bin/pg_dump")
    monkeypatch.setattr(
        "bamdeploy.database.subprocess.run",
        lambda *args, **kwargs: SimpleNamespace(returncode=1, stdout="", stderr="private detail"),
    )
    target = tmp_path / "db.dump"
    with pytest.raises(DatabaseBackupError, match="pg_dump failed"):
        backup_postgresql(target, host="localhost", username="user", database="db")
    assert not target.exists()
    assert not list(tmp_path.glob(".bamdeploy-pg-*.dump"))


def test_postgresql_backup_verification_is_read_only(tmp_path, monkeypatch):
    archive = tmp_path / "db.dump"
    archive.write_bytes(b"dump")
    calls = []

    def fake_run(command, **kwargs):
        calls.append(command)
        return SimpleNamespace(returncode=0, stdout="; header\nTABLE public users\n", stderr="")

    monkeypatch.setattr("bamdeploy.database.shutil.which", lambda name: "/usr/bin/pg_restore")
    monkeypatch.setattr("bamdeploy.database.subprocess.run", fake_run)
    result = verify_postgresql_backup(archive)
    assert result["valid"] is True
    assert result["restored"] is False
    assert calls[0][1] == "--list"


def test_restore_requires_explicit_approval_before_any_command(tmp_path, monkeypatch):
    archive = tmp_path / "backup.dump"
    archive.write_bytes(b"dump")
    monkeypatch.setattr("bamdeploy.database.subprocess.run", lambda *a, **k: pytest.fail("must not run"))
    with pytest.raises(DatabaseBackupError, match="confirm-new-database"):
        restore_postgresql_to_new_database(
            archive, host="localhost", username="user", database="fresh_db"
        )


@pytest.mark.parametrize("name", ["existing-db", "bad;drop", "1starts_with_digit", "x" * 64])
def test_restore_rejects_unsafe_database_identifier(tmp_path, monkeypatch, name):
    archive = tmp_path / "backup.dump"
    archive.write_bytes(b"dump")
    monkeypatch.setattr("bamdeploy.database.verify_postgresql_backup", lambda *a, **k: {"valid": True})
    monkeypatch.setattr("bamdeploy.database.shutil.which", lambda name: "/usr/bin/" + name)
    monkeypatch.setattr("bamdeploy.database.subprocess.run", lambda *a, **k: pytest.fail("must not run"))
    with pytest.raises(DatabaseBackupError, match="identifier"):
        restore_postgresql_to_new_database(
            archive, host="localhost", username="user", database=name, confirm_new_database=True
        )


def test_restore_creates_new_database_then_runs_safe_pg_restore(tmp_path, monkeypatch):
    archive = tmp_path / "backup.dump"
    archive.write_bytes(b"dump")
    calls = []
    monkeypatch.setattr("bamdeploy.database.verify_postgresql_backup", lambda *a, **k: {"valid": True})
    monkeypatch.setattr("bamdeploy.database.shutil.which", lambda name: "/usr/bin/" + name)

    def fake_run(command, **kwargs):
        calls.append((command, kwargs))
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr("bamdeploy.database.subprocess.run", fake_run)
    result = restore_postgresql_to_new_database(
        archive, host="127.0.0.1", username="restore-user", database="fresh_db",
        confirm_new_database=True,
    )
    assert result["restored"] is True
    assert len(calls) == 2
    create_command, create_kwargs = calls[0]
    restore_command, restore_kwargs = calls[1]
    assert 'CREATE DATABASE "fresh_db"' in create_command[-1]
    assert "--dbname=postgres" in create_command
    assert "--dbname=fresh_db" in restore_command
    assert "--single-transaction" in restore_command
    assert "--exit-on-error" in restore_command
    assert "--clean" not in restore_command
    assert "--create" not in restore_command
    assert create_kwargs["shell"] is False and restore_kwargs["shell"] is False


def test_restore_never_drops_database_when_pg_restore_fails(tmp_path, monkeypatch):
    archive = tmp_path / "backup.dump"
    archive.write_bytes(b"dump")
    calls = []
    monkeypatch.setattr("bamdeploy.database.verify_postgresql_backup", lambda *a, **k: {"valid": True})
    monkeypatch.setattr("bamdeploy.database.shutil.which", lambda name: "/usr/bin/" + name)

    def fake_run(command, **kwargs):
        calls.append(command)
        return SimpleNamespace(returncode=0 if len(calls) == 1 else 1, stdout="", stderr="private")

    monkeypatch.setattr("bamdeploy.database.subprocess.run", fake_run)
    with pytest.raises(DatabaseBackupError, match="was not dropped"):
        restore_postgresql_to_new_database(
            archive, host="localhost", username="user", database="fresh_db", confirm_new_database=True
        )
    assert len(calls) == 2
    assert all("dropdb" not in str(command) for command in calls)
    assert all("--clean" not in command for command in calls)


def test_restore_does_not_attempt_restore_if_database_creation_fails(tmp_path, monkeypatch):
    archive = tmp_path / "backup.dump"
    archive.write_bytes(b"dump")
    calls = []
    monkeypatch.setattr("bamdeploy.database.verify_postgresql_backup", lambda *a, **k: {"valid": True})
    monkeypatch.setattr("bamdeploy.database.shutil.which", lambda name: "/usr/bin/" + name)
    monkeypatch.setattr(
        "bamdeploy.database.subprocess.run",
        lambda command, **kwargs: (calls.append(command) or SimpleNamespace(returncode=1, stdout="", stderr="exists")),
    )
    with pytest.raises(DatabaseBackupError, match="already exist"):
        restore_postgresql_to_new_database(
            archive, host="localhost", username="user", database="fresh_db", confirm_new_database=True
        )
    assert len(calls) == 1
