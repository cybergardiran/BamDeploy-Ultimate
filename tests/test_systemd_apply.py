from __future__ import annotations

import os
import subprocess
from types import SimpleNamespace

import pytest

from bamdeploy import systemd_apply
from bamdeploy.systemd_apply import SystemdApplyError, apply_systemd_unit


@pytest.fixture
def systemd_env(tmp_path, monkeypatch):
    unit_dir = tmp_path / "systemd"
    unit_dir.mkdir()
    site = tmp_path / "site"
    release = site / "releases" / "r1"
    release.mkdir(parents=True)
    workdir = site / "current"
    workdir.symlink_to("releases/r1")
    executable = tmp_path / "node"
    executable.write_text("#!/bin/sh\nexit 0\n")
    executable.chmod(0o755)
    monkeypatch.setattr(systemd_apply, "SYSTEMD_UNIT_DIR", unit_dir)
    monkeypatch.setattr(systemd_apply, "render_systemd_unit", lambda unit_name, **kwargs: {"config": "[Service]\\nUser=catalog\\n", "unit_name": unit_name})
    monkeypatch.setattr(systemd_apply.os, "geteuid", lambda: 0)
    monkeypatch.setattr(systemd_apply.os, "access", lambda *args: True)
    monkeypatch.setattr(systemd_apply.shutil, "which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr(systemd_apply.pwd, "getpwnam", lambda name: SimpleNamespace(pw_uid=os.stat(executable).st_uid))
    monkeypatch.setattr(systemd_apply.grp, "getgrnam", lambda name: object())
    calls = []

    def run(command, **kwargs):
        calls.append(command)
        if command[1:3] == ["is-active", "--quiet"]:
            return subprocess.CompletedProcess(command, 3, "", "")
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(systemd_apply, "_run", run)
    return unit_dir, workdir, executable, calls


def test_systemd_apply_dry_run_changes_nothing(systemd_env):
    unit_dir, workdir, executable, calls = systemd_env
    result = apply_systemd_unit(
        "catalog.service", user="catalog", group="catalog",
        working_directory=str(workdir), executable=str(executable),
    )
    assert result["mode"] == "systemd-apply-dry-run"
    assert not list(unit_dir.iterdir())
    assert calls == []


def test_systemd_apply_requires_approval(systemd_env):
    _unit_dir, workdir, executable, _calls = systemd_env
    with pytest.raises(SystemdApplyError, match="approve-mutations"):
        apply_systemd_unit(
            "catalog.service", user="catalog", group="catalog",
            working_directory=str(workdir), executable=str(executable),
            apply=True,
        )


def test_systemd_apply_verifies_then_starts_non_root_service(systemd_env):
    unit_dir, workdir, executable, calls = systemd_env
    result = apply_systemd_unit(
        "catalog.service", user="catalog", group="catalog",
        working_directory=str(workdir), executable=str(executable),
        apply=True, approve_mutations=True, enable=True,
    )
    assert result["service_action"] == "start"
    assert result["enabled"] is True
    assert "User=catalog" in (unit_dir / "catalog.service").read_text()
    verify_index = next(i for i, call in enumerate(calls) if call[1:3] == ["verify", str(unit_dir / "catalog.service")])
    start_index = next(i for i, call in enumerate(calls) if call[1:3] == ["start", "catalog.service"])
    assert verify_index < start_index


def test_systemd_apply_backs_up_existing_unit(systemd_env):
    unit_dir, workdir, executable, _calls = systemd_env
    unit = unit_dir / "catalog.service"
    unit.write_text("old unit")
    result = apply_systemd_unit(
        "catalog.service", user="catalog", group="catalog",
        working_directory=str(workdir), executable=str(executable),
        apply=True, approve_mutations=True, replace_existing=True,
    )
    assert result["backup_path"]
    assert (unit_dir / result["backup_path"].split("/")[-1]).read_text() == "old unit"
    assert "User=catalog" in unit.read_text()


def test_systemd_apply_rolls_back_if_verify_fails(systemd_env, monkeypatch):
    unit_dir, workdir, executable, calls = systemd_env
    unit = unit_dir / "catalog.service"
    unit.write_text("old unit")

    def run(command, **kwargs):
        calls.append(command)
        if command[1:3] == ["is-active", "--quiet"]:
            return subprocess.CompletedProcess(command, 3, "", "")
        if command[1:2] == ["verify"]:
            return subprocess.CompletedProcess(command, 1, "", "invalid")
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(systemd_apply, "_run", run)
    with pytest.raises(SystemdApplyError, match="restore=passed.*manager_rollback=passed"):
        apply_systemd_unit(
            "catalog.service", user="catalog", group="catalog",
            working_directory=str(workdir), executable=str(executable),
            apply=True, approve_mutations=True, replace_existing=True,
        )
    assert unit.read_text() == "old unit"



def test_systemd_apply_rolls_back_after_service_start_failure(systemd_env, monkeypatch):
    unit_dir, workdir, executable, calls = systemd_env
    unit = unit_dir / "catalog.service"
    unit.write_text("known-good unit")
    start_attempts = {"count": 0}

    def run(command, **kwargs):
        calls.append(command)
        if command[1:3] == ["is-active", "--quiet"]:
            return subprocess.CompletedProcess(command, 3, "", "")
        if command[1:3] == ["start", "catalog.service"]:
            start_attempts["count"] += 1
            return subprocess.CompletedProcess(command, 1, "", "start failed")
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(systemd_apply, "_run", run)
    with pytest.raises(
        SystemdApplyError,
        match="restore=passed.*manager_rollback=passed.*service_rollback=passed",
    ):
        apply_systemd_unit(
            "catalog.service", user="catalog", group="catalog",
            working_directory=str(workdir), executable=str(executable),
            apply=True, approve_mutations=True, replace_existing=True,
        )
    assert unit.read_text() == "known-good unit"
    assert start_attempts["count"] == 1
    assert any(call[1:3] == ["stop", "catalog.service"] for call in calls)


def test_systemd_apply_reports_restore_failure(systemd_env, monkeypatch):
    unit_dir, workdir, executable, calls = systemd_env
    unit = unit_dir / "catalog.service"
    unit.write_text("known-good unit")

    def run(command, **kwargs):
        calls.append(command)
        if command[1:3] == ["is-active", "--quiet"]:
            return subprocess.CompletedProcess(command, 3, "", "")
        if command[1:2] == ["verify"]:
            return subprocess.CompletedProcess(command, 1, "", "invalid")
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(systemd_apply, "_run", run)
    monkeypatch.setattr(
        systemd_apply,
        "_restore",
        lambda *_args: (_ for _ in ()).throw(OSError("restore failed")),
    )
    with pytest.raises(
        SystemdApplyError,
        match="restore=failed.*manager_rollback=not-run.*service_rollback=not-run",
    ):
        apply_systemd_unit(
            "catalog.service", user="catalog", group="catalog",
            working_directory=str(workdir), executable=str(executable),
            apply=True, approve_mutations=True, replace_existing=True,
        )
