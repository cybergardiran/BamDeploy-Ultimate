from __future__ import annotations

import os
import subprocess
import uuid
from pathlib import Path

import pytest

from bamdeploy.database import (
    backup_postgresql,
    restore_postgresql_to_new_database,
)


pytestmark = pytest.mark.skipif(
    os.environ.get("BAMDEPLOY_PG_INTEGRATION") != "1",
    reason="requires the disposable PostgreSQL CI service",
)


def _psql(host: str, port: int, username: str, database: str, sql: str) -> str:
    command = [
        "psql", "--no-password", f"--host={host}", f"--port={port}",
        f"--username={username}", f"--dbname={database}", "--tuples-only",
        "--no-align", f"--command={sql}",
    ]
    result = subprocess.run(command, check=True, capture_output=True, text=True, timeout=30)
    return result.stdout.strip()


def test_real_postgresql_backup_and_restore_into_new_database(tmp_path: Path):
    host = os.environ.get("PGHOST", "127.0.0.1")
    port = int(os.environ.get("PGPORT", "5432"))
    username = os.environ.get("PGUSER", "postgres")
    suffix = uuid.uuid4().hex[:12]
    source_db = f"bd_src_{suffix}"
    target_db = f"bd_dst_{suffix}"
    archive = tmp_path / "integration.dump"
    created = []

    try:
        assert _psql(host, port, username, "postgres", f"SELECT 1 FROM pg_database WHERE datname = '{target_db}'") == ""
        _psql(host, port, username, "postgres", f'CREATE DATABASE "{source_db}"')
        created.append(source_db)
        _psql(
            host, port, username, source_db,
            "CREATE TABLE restore_probe (id integer PRIMARY KEY, label text NOT NULL); "
            "INSERT INTO restore_probe VALUES (7, 'round-trip-ok')",
        )
        backup_postgresql(
            archive, host=host, port=port, username=username, database=source_db, timeout=120,
        )
        # The target name was confirmed absent; include it in cleanup even if restore fails
        # after CREATE DATABASE has succeeded.
        created.append(target_db)
        result = restore_postgresql_to_new_database(
            archive, host=host, port=port, username=username, database=target_db,
            confirm_new_database=True, timeout=120,
        )
        assert result["restored"] is True
        assert _psql(
            host, port, username, target_db,
            "SELECT id::text || ':' || label FROM restore_probe WHERE id = 7",
        ) == "7:round-trip-ok"
    finally:
        for database in reversed(created):
            subprocess.run(
                ["dropdb", "--no-password", f"--host={host}", f"--port={port}",
                 f"--username={username}", database],
                check=False, capture_output=True, text=True, timeout=30,
            )
