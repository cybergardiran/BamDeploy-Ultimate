from __future__ import annotations

import sys
import zipfile

from bamdeploy import cli


def test_deploy_zip_cli_builds_manifest_and_defaults_to_dry_run(tmp_path, monkeypatch, capsys):
    source = tmp_path / "source"
    source.mkdir()
    (source / "package.json").write_text('{"name":"demo"}', encoding="utf-8")
    target = tmp_path / "sites" / "example.test"
    target.mkdir(parents=True)
    archive = tmp_path / "release.zip"
    with zipfile.ZipFile(archive, "w") as bundle:
        bundle.writestr("index.html", "hello")

    calls = {}

    def fake_execute(manifest, **kwargs):
        calls["manifest"] = manifest
        calls["kwargs"] = kwargs
        return {"mode": "host-dry-run", "applied": False}

    monkeypatch.setattr(cli, "execute_host_staging", fake_execute)
    monkeypatch.setattr(sys, "argv", [
        "bamdeploy", "deploy-zip", str(source), str(target), str(archive),
        "--release-id", "r-test", "--allowed-site-root", str(target.parent),
        "--public-key", str(tmp_path / "trusted.pub"),
        "--signature", str(tmp_path / "release.sig"),
    ])

    assert cli.main() == 0
    output = capsys.readouterr().out
    assert '"applied": false' in output
    assert calls["manifest"]["release_id"] == "r-test"
    assert calls["kwargs"]["apply"] is False
    assert calls["kwargs"]["approve_mutations"] is False
    assert calls["kwargs"]["activate"] is False


def test_deploy_zip_cli_passes_explicit_approval_and_health_gate(tmp_path, monkeypatch):
    source = tmp_path / "source"
    source.mkdir()
    (source / "package.json").write_text('{"name":"demo"}', encoding="utf-8")
    target = tmp_path / "sites" / "example.test"
    target.mkdir(parents=True)
    archive = tmp_path / "release.zip"
    with zipfile.ZipFile(archive, "w") as bundle:
        bundle.writestr("index.html", "hello")

    captured = {}
    monkeypatch.setattr(cli, "execute_host_staging", lambda manifest, **kwargs: captured.update(kwargs) or {"ok": True})
    monkeypatch.setattr(sys, "argv", [
        "bamdeploy", "deploy-zip", str(source), str(target), str(archive),
        "--release-id", "r-next", "--allowed-site-root", str(target.parent),
        "--public-key", str(tmp_path / "trusted.pub"),
        "--signature", str(tmp_path / "release.sig"),
        "--apply", "--approve-mutations", "--activate",
        "--health-url", "https://example.test/health",
    ])

    assert cli.main() == 0
    assert captured["apply"] is True
    assert captured["approve_mutations"] is True
    assert captured["activate"] is True
    assert captured["health_url"] == "https://example.test/health"
