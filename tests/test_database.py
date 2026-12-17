from __future__ import annotations

import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from bamdeploy.database import (
    DatabaseBackupError,
    backup_postgresql,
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

    result = backup_postgresql(
        target, host="127.0.0.1", username="backup-user", database="appdb"
    )

    command, kwargs = commands[0]
    assert result["format"] == "postgresql-custom"
    assert target.read_bytes() == b"custom-format-dump"
    assert target.stat().st_mode & 0o777 == 0o600
    assert "--no-password" in command
    assert kwargs["shell"] is False
    assert kwargs["timeout"] == 1800
    assert not any("password" in arg.lower() for arg in command)


def test_postgresql_backup_refuses_password_injected_through_bad_fields(tmp_path):
    with pytest.raises(DatabaseBackupError, match="username"):
        backup_postgresql(
            tmp_path / "db.dump", host="localhost", username="", database="appdb"
        )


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
