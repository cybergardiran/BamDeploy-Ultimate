from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

from bamdeploy.database_inventory import inventory_databases


pytestmark = pytest.mark.skipif(
    os.environ.get("BAMDEPLOY_MYSQL_INTEGRATION") != "1",
    reason="set BAMDEPLOY_MYSQL_INTEGRATION=1 in the disposable database CI job",
)


def test_real_mysql_compatible_database_inventory(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    client = shutil.which("mysql")
    assert client, "mysql client must be installed in the integration job"
    host = os.environ.get("MYSQL_HOST", "127.0.0.1")
    port = int(os.environ.get("MYSQL_PORT", "3306"))
    username = os.environ.get("MYSQL_USER", "root")
    password = os.environ["MYSQL_PASSWORD"]

    home = tmp_path / "home"
    home.mkdir()
    option_file = home / ".my.cnf"
    option_file.write_text(
        "[client]\n"
        f"user={username}\n"
        f"password={password}\n"
        f"host={host}\n"
        f"port={port}\n"
    )
    option_file.chmod(0o600)
    monkeypatch.setenv("HOME", str(home))

    subprocess.run(
        [
            client,
            "--batch",
            "--skip-column-names",
            "--execute",
            "CREATE DATABASE bamdeploy_inventory_ci; "
            "CREATE TABLE bamdeploy_inventory_ci.sample (id INT PRIMARY KEY); "
            "INSERT INTO bamdeploy_inventory_ci.sample VALUES (1);",
        ],
        check=True,
        capture_output=True,
        text=True,
        timeout=20,
        shell=False,
    )

    report = inventory_databases(
        "mysql",
        host=host,
        port=port,
        username=username,
        timeout=20,
    )
    database = next(
        item for item in report["databases"]
        if item["name"] == "bamdeploy_inventory_ci"
    )
    assert report["mode"] == "read-only"
    assert report["database_count"] >= 1
    assert database["size_bytes"] >= 0
    assert report["safety"] == {
        "data_changed": False,
        "users_changed": False,
        "configuration_changed": False,
        "passwords_in_arguments": False,
    }
