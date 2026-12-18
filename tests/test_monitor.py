from unittest.mock import Mock

import pytest

from bamdeploy.health import HealthCheckError
from bamdeploy.monitor import monitor_service


def test_monitor_reports_active_service_and_http_health(monkeypatch):
    monkeypatch.setattr("bamdeploy.monitor.shutil.which", lambda _: "/usr/bin/systemctl")
    monkeypatch.setattr("bamdeploy.monitor.subprocess.run", lambda *a, **k: Mock(
        returncode=0, stdout="active\n", stderr=""
    ))
    monkeypatch.setattr("bamdeploy.monitor.health.check_http_health", lambda *a, **k: {
        "healthy": True, "status": 200, "url": "https://example.test/health"
    })
    report = monitor_service("catalog.service", health_url="https://example.test/health")
    assert report["healthy"] is True
    assert report["service"]["active"] is True
    assert report["http"]["status"] == 200
    assert report["safety"]["services_changed"] is False


def test_monitor_reports_inactive_service(monkeypatch):
    monkeypatch.setattr("bamdeploy.monitor.shutil.which", lambda _: "/usr/bin/systemctl")
    monkeypatch.setattr("bamdeploy.monitor.subprocess.run", lambda *a, **k: Mock(
        returncode=3, stdout="inactive\n", stderr=""
    ))
    report = monitor_service("catalog.service")
    assert report["healthy"] is False
    assert report["service"]["status"] == "inactive"


def test_monitor_rejects_untrusted_unit_name():
    with pytest.raises(ValueError):
        monitor_service("catalog.service; touch /tmp/pwned")


def test_monitor_rejects_invalid_health_url():
    with pytest.raises(HealthCheckError):
        monitor_service("catalog.service", health_url="file:///etc/passwd")
