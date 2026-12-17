"""Fixed-command PostgreSQL backup, verification and safe new-database restore."""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path


class DatabaseBackupError(ValueError):
    """Raised when a PostgreSQL backup cannot be safely produced or checked."""


def _new_output(path: str | Path) -> Path:
    target = Path(path).expanduser()
    if not target.is_absolute() or target.exists() or target.is_symlink() or not target.parent.is_dir():
        raise DatabaseBackupError("Backup output must be a new absolute file in an existing directory.")
    current = Path(target.anchor)
    for part in target.parts[1:-1]:
        current /= part
        if current.is_symlink():
            raise DatabaseBackupError("Backup output path contains a symlink component.")
    if target.parent.resolve() != target.parent:
        raise DatabaseBackupError("Backup output parent must be canonical.")
    return target


def _connection_parts(host: str, port: int, username: str, database: str) -> list[str]:
    if not host or len(host) > 255 or any(ch.isspace() for ch in host) or "\x00" in host:
        raise DatabaseBackupError("Invalid PostgreSQL host.")
    if not 1 <= port <= 65535:
        raise DatabaseBackupError("PostgreSQL port must be between 1 and 65535.")
    for value, label in ((username, "username"), (database, "database")):
        if not value or len(value) > 128 or "\x00" in value:
            raise DatabaseBackupError(f"Invalid PostgreSQL {label}.")
    return [f"--host={host}", f"--port={port}", f"--username={username}", f"--dbname={database}"]


def backup_postgresql(
    output: str | Path, *, host: str, port: int = 5432, username: str,
    database: str, timeout: int = 1800,
) -> dict:
    """Run pg_dump with fixed arguments and password prompting disabled."""
    if not 10 <= timeout <= 7200:
        raise DatabaseBackupError("Timeout must be between 10 and 7200 seconds.")
    target = _new_output(output)
    executable = shutil.which("pg_dump")
    if not executable:
        raise DatabaseBackupError("pg_dump is not installed or not on PATH.")
    fd, temporary_name = tempfile.mkstemp(prefix=".bamdeploy-pg-", suffix=".dump", dir=target.parent)
    os.close(fd)
    temporary = Path(temporary_name)
    os.chmod(temporary, 0o600)
    command = [
        executable, "--format=custom", "--no-owner", "--no-acl", "--no-password",
        "--file", str(temporary), *_connection_parts(host, port, username, database),
    ]
    try:
        completed = subprocess.run(
            command, check=False, capture_output=True, text=True, timeout=timeout, shell=False,
        )
        if completed.returncode != 0:
            raise DatabaseBackupError("pg_dump failed; check PostgreSQL connectivity and authentication.")
        if not temporary.is_file() or temporary.stat().st_size == 0:
            raise DatabaseBackupError("pg_dump produced an empty or missing backup.")
        os.replace(temporary, target)
        os.chmod(target, 0o600)
        return {
            "backup": str(target), "bytes": target.stat().st_size, "format": "postgresql-custom",
            "database": database, "verified": False,
            "note": "Backup created. Run verify-postgresql-backup to inspect the archive.",
        }
    except subprocess.TimeoutExpired as exc:
        raise DatabaseBackupError("pg_dump exceeded the configured timeout.") from exc
    finally:
        temporary.unlink(missing_ok=True)


def verify_postgresql_backup(path: str | Path, *, timeout: int = 120) -> dict:
    archive = Path(path).expanduser()
    if archive.is_symlink() or not archive.is_file():
        raise DatabaseBackupError("Database backup must be a regular non-symlink file.")
    if not 5 <= timeout <= 600:
        raise DatabaseBackupError("Verification timeout must be between 5 and 600 seconds.")
    executable = shutil.which("pg_restore")
    if not executable:
        raise DatabaseBackupError("pg_restore is not installed or not on PATH.")
    try:
        result = subprocess.run(
            [executable, "--list", str(archive)], check=False, capture_output=True,
            text=True, timeout=timeout, shell=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise DatabaseBackupError("pg_restore verification timed out.") from exc
    if result.returncode != 0 or not result.stdout.strip():
        raise DatabaseBackupError("pg_restore could not read the backup archive.")
    return {
        "backup": str(archive), "valid": True, "format": "postgresql-custom",
        "entries_reported": sum(
            1 for line in result.stdout.splitlines() if line.strip() and not line.startswith(";")
        ),
        "restored": False,
    }


def restore_postgresql_to_new_database(
    backup: str | Path, *, host: str, port: int = 5432, username: str,
    database: str, confirm_new_database: bool = False, timeout: int = 1800,
) -> dict:
    """Restore to a newly-created database only; never drops, cleans or overwrites.

    A failed restore intentionally leaves the newly-created database in place for
    inspection. Operators must decide how to handle it; this function never drops it.
    """
    if not confirm_new_database:
        raise DatabaseBackupError("Explicit --confirm-new-database approval is required.")
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,62}", database):
        raise DatabaseBackupError("Target database name must be a simple PostgreSQL identifier (1-63 chars).")
    if not 10 <= timeout <= 7200:
        raise DatabaseBackupError("Restore timeout must be between 10 and 7200 seconds.")
    archive = Path(backup).expanduser()
    if archive.is_symlink() or not archive.is_file():
        raise DatabaseBackupError("Database backup must be a regular non-symlink file.")
    verify_postgresql_backup(archive)
    connection = _connection_parts(host, port, username, "postgres")
    psql = shutil.which("psql")
    pg_restore = shutil.which("pg_restore")
    if not psql or not pg_restore:
        raise DatabaseBackupError("psql and pg_restore must both be installed.")
    create_sql = f'CREATE DATABASE "{database}"'
    try:
        created = subprocess.run(
            [psql, *connection, "--no-password", "--set=ON_ERROR_STOP=1", f"--command={create_sql}"],
            check=False, capture_output=True, text=True, timeout=60, shell=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise DatabaseBackupError("Database creation timed out; inspect the server before retrying.") from exc
    if created.returncode != 0:
        raise DatabaseBackupError(
            "Could not create the target database. It may already exist; no existing database was modified."
        )
    restore_command = [
        pg_restore, "--exit-on-error", "--single-transaction", "--no-owner", "--no-acl",
        "--no-password", f"--host={host}", f"--port={port}", f"--username={username}",
        f"--dbname={database}", str(archive),
    ]
    try:
        restored = subprocess.run(
            restore_command, check=False, capture_output=True, text=True,
            timeout=timeout, shell=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise DatabaseBackupError(
            f"Restore timed out. Newly created database '{database}' was not dropped; inspect it before retrying."
        ) from exc
    if restored.returncode != 0:
        raise DatabaseBackupError(
            f"Restore failed. Newly created database '{database}' was not dropped; inspect it before retrying."
        )
    return {
        "backup": str(archive), "database": database, "created_new_database": True,
        "restored": True, "format": "postgresql-custom",
        "note": "Restored transactionally into a newly-created database. No existing database was dropped or overwritten.",
    }
