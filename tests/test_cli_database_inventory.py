import json
import sys

from bamdeploy import cli


def test_db_inventory_cli_emits_read_only_report(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", [
        "bamdeploy", "db-inventory", "--engine", "postgresql",
        "--host", "127.0.0.1", "--username", "readonly",
    ])
    monkeypatch.setattr(cli, "inventory_databases", lambda *a, **k: {
        "engine": "postgresql", "database_count": 1,
        "databases": [{"name": "appdb"}], "mode": "read-only",
    })
    assert cli.main() == 0
    report = json.loads(capsys.readouterr().out)
    assert report["database_count"] == 1
    assert report["mode"] == "read-only"


def test_db_inventory_cli_returns_two_on_connection_error(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", [
        "bamdeploy", "db-inventory", "--engine", "mysql",
    ])
    monkeypatch.setattr(cli, "inventory_databases", lambda *a, **k: (_ for _ in ()).throw(
        cli.DatabaseInventoryError("connection unavailable")
    ))
    assert cli.main() == 2
    assert "connection unavailable" in capsys.readouterr().err
