"""Read-only inventory of PostgreSQL or MySQL/MariaDB databases."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from typing import Any


class DatabaseInventoryError(ValueError):
    """Raised when a read-only database inventory cannot be completed."""


_IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_.-]{0,127}$")
_PG_QUERY = (
    "SELECT COALESCE(json_agg(json_build_object("
    "'name', datname, 'owner', pg_catalog.pg_get_userbyid(datdba), "
    "'size_bytes', pg_catalog.pg_database_size(datname), "
    "'connectable', datallowconn) ORDER BY datname), '[]'::json)::text "
    "FROM pg_catalog.pg_database"
)
_MYSQL_QUERY = (
    "SELECT COALESCE(JSON_ARRAYAGG(JSON_OBJECT("
    "'name', s.SCHEMA_NAME, 'size_bytes', COALESCE(t.total_bytes, 0))"
    "), JSON_ARRAY()) FROM information_schema.SCHEMATA s "
    "LEFT JOIN (SELECT TABLE_SCHEMA, SUM(DATA_LENGTH + INDEX_LENGTH) AS total_bytes "
    "FROM information_schema.TABLES GROUP BY TABLE_SCHEMA) t "
    "ON t.TABLE_SCHEMA = s.SCHEMA_NAME"
)


def inventory_databases(
    engine: str,
    *,
    host: str = "localhost",
    port: int | None = None,
    username: str | None = None,
    timeout: int = 15,
) -> dict[str, Any]:
    """List database metadata using client defaults; never accepts passwords."""
    if engine not in {"postgresql", "mysql", "mariadb"}:
        raise DatabaseInventoryError("Engine must be postgresql, mysql or mariadb.")
    if not isinstance(host, str) or not host or len(host) > 255 or any(c.isspace() for c in host) or "\x00" in host:
        raise DatabaseInventoryError("Invalid database host.")
    default_port = 5432 if engine == "postgresql" else 3306
    port = default_port if port is None else port
    if not isinstance(port, int) or isinstance(port, bool) or not 1 <= port <= 65535:
        raise DatabaseInventoryError("Port must be between 1 and 65535.")
    if username is not None and (not _IDENT.fullmatch(username)):
        raise DatabaseInventoryError("Username must be a simple identifier.")
    if not isinstance(timeout, int) or isinstance(timeout, bool) or not 3 <= timeout <= 120:
        raise DatabaseInventoryError("Timeout must be between 3 and 120 seconds.")

    client = "psql" if engine == "postgresql" else "mysql"
    executable = shutil.which(client)
    if not executable:
        raise DatabaseInventoryError(f"{client} client is not installed or not on PATH.")

    if engine == "postgresql":
        command = [
            executable, "--no-psqlrc", "--no-password", "--tuples-only",
            "--no-align", "--dbname=postgres", f"--host={host}", f"--port={port}",
            "--command", _PG_QUERY,
        ]
        if username:
            command.append(f"--username={username}")
    else:
        command = [
            executable, "--batch", "--skip-column-names", f"--host={host}",
            f"--port={port}", "--execute", _MYSQL_QUERY,
        ]
        if username:
            command.append(f"--user={username}")

    try:
        completed = subprocess.run(
            command, check=False, capture_output=True, text=True,
            timeout=timeout, shell=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise DatabaseInventoryError("Database inventory timed out.") from exc
    except OSError as exc:
        raise DatabaseInventoryError("Could not start the database client.") from exc
    if completed.returncode != 0:
        # Never echo client stderr: it can contain connection or environment details.
        raise DatabaseInventoryError(
            "Database inventory failed. Check connectivity and client-side authentication configuration."
        )
    try:
        raw = completed.stdout.strip()
        databases = json.loads(raw or "[]")
    except (TypeError, json.JSONDecodeError) as exc:
        raise DatabaseInventoryError("Database client returned invalid inventory data.") from exc
    if not isinstance(databases, list) or any(not isinstance(item, dict) for item in databases):
        raise DatabaseInventoryError("Database client returned an unexpected inventory shape.")
    return {
        "engine": engine,
        "endpoint": {"host": host, "port": port},
        "database_count": len(databases),
        "databases": databases,
        "mode": "read-only",
        "safety": {
            "data_changed": False,
            "users_changed": False,
            "configuration_changed": False,
            "passwords_in_arguments": False,
        },
    }
