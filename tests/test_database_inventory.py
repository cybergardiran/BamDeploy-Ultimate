from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from bamdeploy.database_inventory import DatabaseInventoryError, inventory_databases


@pytest.mark.parametrize(
    ("engine", "client", "expected_query"),
    [
        ("postgresql", "psql", "pg_catalog.pg_database"),
        ("mysql", "mysql", "information_schema.SCHEMATA"),
        ("mariadb", "mysql", "information_schema.SCHEMATA"),
    ],
)
def test_inventory_uses_fixed_read_only_query_and_parses_json(monkeypatch, engine, client, expected_query):
    calls = []

    def fake_run(command, **kwargs):
        calls.append((command, kwargs))
        return SimpleNamespace(returncode=0, stdout='[{"name":"appdb","size_bytes":42}]\n', stderr="")

    monkeypatch.setattr("bamdeploy.database_inventory.shutil.which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr("bamdeploy.database_inventory.subprocess.run", fake_run)
    report = inventory_databases(engine, host="127.0.0.1", username="reader")
    command, kwargs = calls[0]
    assert command[0] == f"/usr/bin/{client}"
    assert expected_query in " ".join(command)
    assert report["database_count"] == 1
    assert report["databases"][0]["name"] == "appdb"
    assert report["mode"] == "read-only"
    assert kwargs["shell"] is False
    assert kwargs["timeout"] == 15
    assert not any("password" in arg.lower() and "=" in arg for arg in command)


def test_inventory_rejects_bad_engine_before_running(monkeypatch):
    monkeypatch.setattr("bamdeploy.database_inventory.subprocess.run", lambda *a, **k: pytest.fail("must not run"))
    with pytest.raises(DatabaseInventoryError, match="Engine"):
        inventory_databases("sqlite")


def test_inventory_rejects_invalid_username_and_port(monkeypatch):
    monkeypatch.setattr("bamdeploy.database_inventory.subprocess.run", lambda *a, **k: pytest.fail("must not run"))
    with pytest.raises(DatabaseInventoryError, match="Username"):
        inventory_databases("mysql", username="reader;DROP")
    with pytest.raises(DatabaseInventoryError, match="Port"):
        inventory_databases("postgresql", port=70000)


def test_inventory_does_not_expose_client_stderr(monkeypatch):
    monkeypatch.setattr("bamdeploy.database_inventory.shutil.which", lambda _: "/usr/bin/psql")
    monkeypatch.setattr(
        "bamdeploy.database_inventory.subprocess.run",
        lambda *a, **k: SimpleNamespace(returncode=1, stdout="", stderr="secret connection detail"),
    )
    with pytest.raises(DatabaseInventoryError, match="client-side authentication") as error:
        inventory_databases("postgresql")
    assert "secret connection detail" not in str(error.value)


def test_inventory_rejects_invalid_json(monkeypatch):
    monkeypatch.setattr("bamdeploy.database_inventory.shutil.which", lambda _: "/usr/bin/mysql")
    monkeypatch.setattr(
        "bamdeploy.database_inventory.subprocess.run",
        lambda *a, **k: SimpleNamespace(returncode=0, stdout="not-json", stderr=""),
    )
    with pytest.raises(DatabaseInventoryError, match="invalid inventory data"):
        inventory_databases("mysql")
