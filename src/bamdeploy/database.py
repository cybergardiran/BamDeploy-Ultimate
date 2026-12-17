"""Fixed-command PostgreSQL backup primitives; no restore or migration execution."""
from __future__ import annotations

import os
import shutil
import stat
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
    if not host or len(host) > 255 or any(ch.isspace() for ch in host):
        raise DatabaseBackupError("Invalid PostgreSQL host.")
    if not 1 <= port <= 65535:
        raise DatabaseBackupError("PostgreSQL port must be between 1 and 65535.")
    for value, label in ((username, "username"), (database, "database")):
        if not value or len(value) > 128 or "\x00" in value:
            raise DatabaseBackupError(f"Invalid PostgreSQL {label}.")
    return ["--host", host, "--port", str(port), "--username", username, "--dbname", database]


def backup_postgresql(
    output: str | Path,
    *,
    host: str,
    port: int = 5432,
    username: str,
    database: str,
    timeout: int = 1800,
) -> dict:
    """Run pg_dump with fixed arguments and password prompting disabled.

    Authentication may use an existing PGPASSFILE or other libpq environment
    configuration. Passwords are never accepted as CLI arguments.
    """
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
        return {"backup": str(target), "bytes": target.stat().st_size, "format": "postgresql-custom",
                "database": database, "verified": False,
                "note": "Backup created. Run database-verify-backup to inspect the archive; no restore was performed."}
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
    return {"backup": str(archive), "valid": True, "format": "postgresql-custom",
            "entries_reported": sum(1 for line in result.stdout.splitlines() if line.strip() and not line.startswith(";")),
            "restored": False}
