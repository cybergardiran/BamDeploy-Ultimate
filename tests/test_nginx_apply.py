from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

from bamdeploy import nginx_apply
from bamdeploy.nginx_apply import NginxApplyError, apply_nginx_site


@pytest.fixture
def nginx_dirs(tmp_path, monkeypatch):
    available = tmp_path / "sites-available"
    enabled = tmp_path / "sites-enabled"
    available.mkdir()
    enabled.mkdir()
    monkeypatch.setattr(nginx_apply, "NGINX_AVAILABLE", available)
    monkeypatch.setattr(nginx_apply, "NGINX_ENABLED", enabled)
    monkeypatch.setattr(nginx_apply.shutil, "which", lambda name: f"/usr/sbin/{name}")
    monkeypatch.setattr(nginx_apply.os, "geteuid", lambda: 0)
    calls = []

    def run(command, **kwargs):
        calls.append(command)
        if command[1:3] == ["is-active", "--quiet"]:
            return subprocess.CompletedProcess(command, 0, "", "")
        return subprocess.CompletedProcess(command, 0, "ok", "")

    monkeypatch.setattr(nginx_apply, "_run", run)
    return available, enabled, calls


def test_nginx_apply_dry_run_changes_nothing(nginx_dirs):
    available, enabled, calls = nginx_dirs
    result = apply_nginx_site("shop.example.com", "/var/www/shop/current/public")
    assert result["mode"] == "nginx-apply-dry-run"
    assert not list(available.iterdir())
    assert not list(enabled.iterdir())
    assert calls == []


def test_nginx_apply_requires_explicit_approval(nginx_dirs):
    with pytest.raises(NginxApplyError, match="approve-mutations"):
        apply_nginx_site(
            "shop.example.com", "/var/www/shop/current/public",
            apply=True,
        )


def test_nginx_apply_validates_before_reload(nginx_dirs):
    available, enabled, calls = nginx_dirs
    result = apply_nginx_site(
        "shop.example.com", "/var/www/shop/current/public",
        apply=True, approve_mutations=True,
    )
    assert result["applied"] is True
    assert (available / "shop.example.com").is_file()
    assert os.readlink(enabled / "shop.example.com") == "../sites-available/shop.example.com"
    assert calls[-2][1:] == ["-t"]
    assert calls[-1][1:] == ["reload", "nginx"]


def test_nginx_apply_refuses_existing_config_without_replace(nginx_dirs):
    available, _enabled, _calls = nginx_dirs
    (available / "shop.example.com").write_text("existing")
    with pytest.raises(NginxApplyError, match="replace-existing"):
        apply_nginx_site(
            "shop.example.com", "/var/www/shop/current/public",
            apply=True, approve_mutations=True,
        )


def test_nginx_apply_keeps_backup_and_replaces_existing(nginx_dirs):
    available, _enabled, _calls = nginx_dirs
    config = available / "shop.example.com"
    config.write_text("old config")
    result = apply_nginx_site(
        "shop.example.com", "/var/www/shop/current/public",
        apply=True, approve_mutations=True, replace_existing=True,
    )
    assert result["backup_path"]
    assert (available / Path(result["backup_path"]).name).read_text() == "old config"
    assert "server_name shop.example.com;" in config.read_text()


def test_nginx_apply_rolls_back_when_nginx_test_fails(nginx_dirs, monkeypatch):
    available, enabled, calls = nginx_dirs
    config = available / "shop.example.com"
    config.write_text("known-good")
    fail_once = {"nginx": True}

    def run(command, **kwargs):
        calls.append(command)
        if command[1:3] == ["is-active", "--quiet"]:
            return subprocess.CompletedProcess(command, 0, "", "")
        if command[1:] == ["-t"] and fail_once["nginx"]:
            fail_once["nginx"] = False
            return subprocess.CompletedProcess(command, 1, "", "invalid")
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(nginx_apply, "_run", run)
    with pytest.raises(NginxApplyError, match="restore=passed.*rollback_validation=passed.*rollback_reload=passed"):
        apply_nginx_site(
            "shop.example.com", "/var/www/shop/current/public",
            apply=True, approve_mutations=True, replace_existing=True,
        )
    assert config.read_text() == "known-good"
    assert not (enabled / "shop.example.com").exists()



def test_nginx_apply_rolls_back_when_reload_fails(nginx_dirs, monkeypatch):
    available, enabled, calls = nginx_dirs
    config = available / "shop.example.com"
    config.write_text("known-good")
    reload_attempts = {"count": 0}

    def run(command, **kwargs):
        calls.append(command)
        if command[1:3] == ["is-active", "--quiet"]:
            return subprocess.CompletedProcess(command, 0, "", "")
        if command[1:] == ["reload", "nginx"]:
            reload_attempts["count"] += 1
            if reload_attempts["count"] == 1:
                return subprocess.CompletedProcess(command, 1, "", "reload failed")
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(nginx_apply, "_run", run)
    with pytest.raises(NginxApplyError, match="restore=passed.*rollback_validation=passed.*rollback_reload=passed"):
        apply_nginx_site(
            "shop.example.com", "/var/www/shop/current/public",
            apply=True, approve_mutations=True, replace_existing=True,
        )
    assert config.read_text() == "known-good"
    assert not (enabled / "shop.example.com").exists()
    assert reload_attempts["count"] == 2


def test_nginx_apply_reports_restore_failure(nginx_dirs, monkeypatch):
    available, _enabled, calls = nginx_dirs
    config = available / "shop.example.com"
    config.write_text("known-good")

    def run(command, **kwargs):
        calls.append(command)
        if command[1:3] == ["is-active", "--quiet"]:
            return subprocess.CompletedProcess(command, 0, "", "")
        if command[1:] == ["-t"]:
            return subprocess.CompletedProcess(command, 1, "", "invalid")
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(nginx_apply, "_run", run)
    monkeypatch.setattr(
        nginx_apply, "_restore_file",
        lambda *_args: (_ for _ in ()).throw(OSError("restore failed")),
    )
    with pytest.raises(NginxApplyError, match="restore=failed.*rollback_validation=not-run"):
        apply_nginx_site(
            "shop.example.com", "/var/www/shop/current/public",
            apply=True, approve_mutations=True, replace_existing=True,
        )
