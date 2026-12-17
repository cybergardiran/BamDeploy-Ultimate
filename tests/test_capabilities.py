from __future__ import annotations

import subprocess

from bamdeploy import capabilities


def test_reports_missing_host_tools(monkeypatch) -> None:
    monkeypatch.setattr(capabilities.shutil, "which", lambda _name: None)
    monkeypatch.setattr(capabilities.Path, "is_dir", lambda _self: False)

    report = capabilities.probe_host_capabilities()

    assert report["service_manager"]["systemd"]["available"] is False
    assert report["web_servers"]["nginx"]["available"] is False
    assert report["web_servers"]["apache"]["available"] is False
    assert report["php_fpm"]["available"] is False
    assert report["safety"]["read_only"] is True


def test_probes_binary_without_shell(monkeypatch) -> None:
    calls = []

    def fake_run(args, **kwargs):
        calls.append((args, kwargs))
        return subprocess.CompletedProcess(args, 0, stdout="nginx version: test\n", stderr="")

    monkeypatch.setattr(capabilities.shutil, "which", lambda name: "/usr/sbin/nginx" if name == "nginx" else None)
    monkeypatch.setattr(capabilities.subprocess, "run", fake_run)

    report = capabilities._probe_binary(("nginx",), ("-v",))

    assert report["available"] is True
    assert report["version"] == "nginx version: test"
    assert calls[0][0] == ["/usr/sbin/nginx", "-v"]
    assert calls[0][1]["shell"] is False
    assert calls[0][1]["timeout"] == 3


def test_version_probe_timeout_is_nonfatal(monkeypatch) -> None:
    def timeout(*_args, **_kwargs):
        raise subprocess.TimeoutExpired("nginx", 3)

    monkeypatch.setattr(capabilities.shutil, "which", lambda name: "/usr/sbin/nginx" if name == "nginx" else None)
    monkeypatch.setattr(capabilities.subprocess, "run", timeout)

    report = capabilities._probe_binary(("nginx",), ("-v",))

    assert report["available"] is True
    assert report["version_probe"] == "failed"
    assert report["version"] is None
