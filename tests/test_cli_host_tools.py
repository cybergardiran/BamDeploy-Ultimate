import json
import sys

from bamdeploy import cli


def test_host_preflight_cli_emits_read_only_report(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["bamdeploy", "host-preflight"])
    monkeypatch.setattr(cli, "inspect_ubuntu_host", lambda: {
        "readiness": "supported-baseline", "safety": {"read_only": True}
    })
    assert cli.main() == 0
    report = json.loads(capsys.readouterr().out)
    assert report["readiness"] == "supported-baseline"
    assert report["safety"]["read_only"] is True


def test_monitor_cli_returns_zero_when_healthy(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", [
        "bamdeploy", "monitor", "--unit", "demo.service",
        "--health-url", "https://demo.example/health",
    ])
    monkeypatch.setattr(cli, "monitor_service", lambda *a, **k: {
        "healthy": True, "mode": "read-only"
    })
    assert cli.main() == 0
    assert json.loads(capsys.readouterr().out)["healthy"] is True


def test_monitor_cli_returns_one_when_unhealthy(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["bamdeploy", "monitor", "--unit", "demo.service"])
    monkeypatch.setattr(cli, "monitor_service", lambda *a, **k: {
        "healthy": False, "mode": "read-only"
    })
    assert cli.main() == 1
    assert json.loads(capsys.readouterr().out)["healthy"] is False


def test_monitor_cli_returns_two_for_invalid_input(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["bamdeploy", "monitor", "--unit", "bad"])
    monkeypatch.setattr(cli, "monitor_service", lambda *a, **k: (_ for _ in ()).throw(
        ValueError("invalid unit")
    ))
    assert cli.main() == 2
    assert "invalid unit" in capsys.readouterr().err


def test_build_plan_cli_emits_suggestions_without_execution(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(sys, "argv", ["bamdeploy", "build-plan", str(tmp_path)])
    assert cli.main() == 0
    report = json.loads(capsys.readouterr().out)
    assert report["mode"] == "review-only"
    assert report["execution_performed"] is False
