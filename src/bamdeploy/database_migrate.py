"""Backup-first, transaction-scoped PostgreSQL SQL migration runner."""
from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

from bamdeploy.database import (
    DatabaseBackupError,
    backup_postgresql,
    verify_postgresql_backup,
)


class MigrationError(ValueError):
    """Raised when a database migration fails a safety gate."""


_FORBIDDEN_SQL = (
    re.compile(r"^\s*\\", re.MULTILINE),
    re.compile(r"\b(?:BEGIN|COMMIT|ROLLBACK|END\s+TRANSACTION)\b", re.IGNORECASE),
    re.compile(r"\b(?:CREATE|DROP|ALTER)\s+DATABASE\b", re.IGNORECASE),
    re.compile(r"\bVACUUM\b", re.IGNORECASE),
    re.compile(r"\b(?:CREATE|REINDEX)\s+(?:UNIQUE\s+)?INDEX\s+CONCURRENTLY\b", re.IGNORECASE),
)


def _migration_file(path: str | Path) -> tuple[Path, str]:
    source = Path(path).expanduser()
    if source.is_symlink() or not source.is_file():
        raise MigrationError("Migration must be an existing regular non-symlink SQL file.")
    if source.suffix.lower() not in {".sql"}:
        raise MigrationError("Migration input must have a .sql extension.")
    if source.stat().st_size == 0 or source.stat().st_size > 10 * 1024 * 1024:
        raise MigrationError("Migration SQL must be between 1 byte and 10 MiB.")
    try:
        sql = source.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        raise MigrationError("Migration SQL must be readable UTF-8 text.") from exc
    if not sql.strip():
        raise MigrationError("Migration SQL cannot be empty.")
    if any(pattern.search(sql) for pattern in _FORBIDDEN_SQL):
        raise MigrationError(
            "Migration contains psql meta-commands, transaction control, database DDL, "
            "VACUUM or concurrent-index syntax; split these into a separately reviewed operation."
        )
    return source.resolve(strict=True), sql


def migrate_postgresql_with_backup(
    migration: str | Path,
    backup_output: str | Path,
    *,
    host: str,
    port: int = 5432,
    username: str,
    database: str,
    apply: bool = False,
    approve_migration: bool = False,
    timeout: int = 1800,
    actor: str = "local-operator",
) -> dict[str, Any]:
    """Verify a fresh pg_dump backup before running a single-transaction SQL file."""
    source, sql = _migration_file(migration)
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,62}", database):
        raise MigrationError("Target database name must be a simple PostgreSQL identifier.")
    if not 10 <= timeout <= 7200:
        raise MigrationError("Timeout must be between 10 and 7200 seconds.")
    if not actor or len(actor) > 80 or any(not (c.isalnum() or c in "_.@-") for c in actor):
        raise MigrationError("Actor must contain 1-80 safe characters.")
    backup = Path(backup_output).expanduser()
    if not backup.is_absolute() or backup.exists() or backup.is_symlink() or not backup.parent.is_dir():
        raise MigrationError("Backup output must be a new absolute file in an existing directory.")
    if not apply:
        return {
            "mode": "postgresql-migration-dry-run", "applied": False,
            "database": database, "migration": str(source), "migration_bytes": len(sql.encode()),
            "backup_destination": str(backup), "backup_required_before_migration": True,
            "transactional": True, "actor": actor,
            "note": "No database connection or filesystem mutation occurred.",
        }
    if not approve_migration:
        raise MigrationError("--approve-migration is required with --apply.")
    psql = shutil.which("psql")
    if not psql:
        raise MigrationError("psql is not installed or not on PATH.")
    backup_result = backup_postgresql(
        backup, host=host, port=port, username=username, database=database, timeout=timeout,
    )
    verified = verify_postgresql_backup(backup)
    if not verified.get("valid"):
        raise MigrationError("Database backup verification failed; migration was not started.")
    command = [
        psql, f"--host={host}", f"--port={port}", f"--username={username}",
        f"--dbname={database}", "--no-password", "--no-psqlrc",
        "--set=ON_ERROR_STOP=1", "--single-transaction", f"--file={source}",
    ]
    try:
        completed = subprocess.run(
            command, check=False, capture_output=True, text=True,
            timeout=timeout, shell=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise MigrationError(
            f"Migration timed out. Verified backup remains at {backup}; inspect database state before retrying."
        ) from exc
    except OSError as exc:
        raise MigrationError(f"psql could not be started. Verified backup remains at {backup}.") from exc
    if completed.returncode != 0:
        raise MigrationError(
            f"Migration failed and transaction was instructed to roll back. Verified backup remains at {backup}; inspect database state."
        )
    return {
        "mode": "postgresql-migration-applied", "applied": True,
        "database": database, "migration": str(source),
        "backup": backup_result, "backup_verification": verified,
        "transactional": True, "migration_status": "success",
        "actor": actor,
        "note": "A verified custom-format backup was created before the SQL migration. No database was dropped or recreated.",
    }
