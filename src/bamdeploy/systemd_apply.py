"""Explicit, rollback-aware systemd unit installation and service activation."""
from __future__ import annotations

# ruff: noqa: I001 -- keep stdlib import groups explicit.

import grp
import os
import pwd
import shutil
import stat
import subprocess
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from bamdeploy.systemd import render_systemd_unit


SYSTEMD_UNIT_DIR = Path("/etc/systemd/system")


class SystemdApplyError(ValueError):
    """Raised when a live systemd change cannot be performed safely."""


def _run(command: list[str], *, timeout: int = 30) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(
            command, check=False, capture_output=True, text=True,
            timeout=timeout, shell=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise SystemdApplyError(f"Command could not complete: {Path(command[0]).name}") from exc


def _restore(path: Path, backup: Path | None) -> None:
    if backup is None:
        path.unlink(missing_ok=True)
        return
    temporary = path.parent / f".{path.name}.{uuid.uuid4().hex}.restore"
    shutil.copy2(backup, temporary, follow_symlinks=False)
    os.replace(temporary, path)


def apply_systemd_unit(
    unit_name: str,
    *,
    user: str,
    group: str,
    working_directory: str,
    executable: str,
    arguments: tuple[str, ...] | list[str] = (),
    read_write_paths: tuple[str, ...] | list[str] = (),
    environment_file: str | None = None,
    apply: bool = False,
    approve_mutations: bool = False,
    replace_existing: bool = False,
    enable: bool = False,
    actor: str = "local-operator",
) -> dict[str, Any]:
    """Install a hardened non-root service unit, verify it, then start/restart it."""
    rendered = render_systemd_unit(
        unit_name, user=user, group=group, working_directory=working_directory,
        executable=executable, arguments=arguments,
        read_write_paths=read_write_paths, environment_file=environment_file,
    )
    if not actor or len(actor) > 80 or any(not (c.isalnum() or c in "_.@-") for c in actor):
        raise SystemdApplyError("Actor must contain 1-80 safe characters.")
    if apply and not approve_mutations:
        raise SystemdApplyError("--approve-mutations is required with --apply.")
    unit_path = SYSTEMD_UNIT_DIR / unit_name
    if unit_path.is_symlink() or (unit_path.exists() and not unit_path.is_file()):
        raise SystemdApplyError("Existing unit path must be a regular non-symlink file.")
    existed = unit_path.is_file()
    if existed and not replace_existing:
        raise SystemdApplyError("Unit already exists; use --replace-existing to back it up and replace it.")
    plan = {
        "mode": "systemd-apply-dry-run", "applied": False, "unit_name": unit_name,
        "unit_path": str(unit_path), "will_backup_existing": existed,
        "will_verify": "systemd-analyze verify",
        "will_reload_manager": "systemctl daemon-reload",
        "will_start_or_restart": unit_name,
        "will_enable": enable,
        "service_user": user, "service_group": group, "actor": actor,
    }
    if not apply:
        return plan
    if os.geteuid() != 0:
        raise SystemdApplyError("Applying systemd units requires root; dry-run is available to any user.")
    if SYSTEMD_UNIT_DIR.is_symlink() or not SYSTEMD_UNIT_DIR.is_dir() or not os.access(SYSTEMD_UNIT_DIR, os.W_OK | os.X_OK):
        raise SystemdApplyError("Systemd unit directory must be an existing writable real directory.")
    try:
        service_account = pwd.getpwnam(user)
        grp.getgrnam(group)
    except KeyError as exc:
        raise SystemdApplyError("The configured non-root service account/group must already exist.") from exc
    try:
        executable_path = Path(executable).resolve(strict=True)
    except OSError as exc:
        raise SystemdApplyError("Service executable must resolve to an existing file.") from exc
    if (
        not executable_path.is_file()
        or not os.access(executable_path, os.X_OK)
        or executable_path.stat().st_uid not in (0, service_account.pw_uid)
        or stat.S_IMODE(executable_path.stat().st_mode) & 0o022
    ):
        raise SystemdApplyError("Resolved service executable must be root-owned, executable and not group/world-writable.")
    rendered = render_systemd_unit(
        unit_name, user=user, group=group, working_directory=working_directory,
        executable=str(executable_path), arguments=arguments,
        read_write_paths=read_write_paths, environment_file=environment_file,
    )
    workdir = Path(working_directory)
    if not workdir.is_absolute() or workdir.name != "current" or not workdir.is_symlink():
        raise SystemdApplyError("Working directory must be the managed current/ release symlink.")
    link_target = Path(os.readlink(workdir))
    if link_target.is_absolute() or len(link_target.parts) != 2 or link_target.parts[0] != "releases":
        raise SystemdApplyError("Current symlink must point to a relative releases/<release-id> target.")
    resolved_workdir = workdir.resolve(strict=True)
    site_root = workdir.parent
    if resolved_workdir.parent != site_root / "releases" or not resolved_workdir.is_dir() or resolved_workdir.is_symlink():
        raise SystemdApplyError("Current symlink target must be a real release directory inside this site.")
    if environment_file:
        env_path = Path(environment_file)
        if env_path.is_symlink() or not env_path.is_file():
            raise SystemdApplyError("Environment file must already exist as a regular non-symlink file.")
        env_stat = env_path.stat()
        if env_stat.st_uid != 0 or stat.S_IMODE(env_stat.st_mode) & 0o077:
            raise SystemdApplyError("Environment file must be root-owned and not accessible to group/others.")
    analyze = shutil.which("systemd-analyze")
    systemctl = shutil.which("systemctl")
    if not analyze or not systemctl:
        raise SystemdApplyError("systemd-analyze and systemctl are required; package installation is not attempted.")
    backup: Path | None = None
    if existed:
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        backup = SYSTEMD_UNIT_DIR / f".{unit_name}.bamdeploy-{stamp}-{uuid.uuid4().hex[:8]}.bak"
        shutil.copy2(unit_path, backup, follow_symlinks=False)
    temporary = SYSTEMD_UNIT_DIR / f".{unit_name}.{uuid.uuid4().hex}.tmp"
    was_active: bool | None = None
    unit_replaced = False
    service_action_attempted = False
    try:
        fd = os.open(
            temporary,
            os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0),
            0o644,
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n", closefd=False) as stream:
                stream.write(rendered["config"])
                stream.flush()
                os.fsync(stream.fileno())
        finally:
            os.close(fd)

        active_result = _run([systemctl, "is-active", "--quiet", unit_name], timeout=10)
        if active_result.returncode not in (0, 3):
            raise SystemdApplyError("Could not determine the current service state safely.")
        was_active = active_result.returncode == 0

        os.replace(temporary, unit_path)
        unit_replaced = True
        verified = _run([analyze, "verify", str(unit_path)], timeout=30)
        if verified.returncode != 0:
            raise SystemdApplyError("systemd-analyze verify rejected the candidate unit.")
        reloaded = _run([systemctl, "daemon-reload"], timeout=30)
        if reloaded.returncode != 0:
            raise SystemdApplyError("systemctl daemon-reload failed.")
        action = "restart" if was_active else "start"
        service_action_attempted = True
        started = _run([systemctl, action, unit_name], timeout=60)
        if started.returncode != 0:
            raise SystemdApplyError(f"systemctl {action} failed.")
        if enable:
            enabled = _run([systemctl, "enable", unit_name], timeout=30)
            if enabled.returncode != 0:
                raise SystemdApplyError("systemctl enable failed.")
    except Exception as exc:
        temporary_status = "not-needed"
        restore_status = "not-needed"
        manager_status = "not-run"
        service_status = "not-run"
        if temporary.exists() or temporary.is_symlink():
            try:
                temporary.unlink(missing_ok=True)
                temporary_status = "passed"
            except OSError:
                temporary_status = "failed"

        if unit_replaced:
            try:
                _restore(unit_path, backup)
                restore_status = "passed"
            except (OSError, shutil.Error):
                restore_status = "failed"

            if restore_status == "passed":
                try:
                    rollback_reload = _run([systemctl, "daemon-reload"], timeout=30)
                    manager_status = "passed" if rollback_reload.returncode == 0 else "failed"
                except SystemdApplyError:
                    manager_status = "failed"

                if manager_status == "passed" and service_action_attempted and was_active is not None:
                    try:
                        rollback_action = "restart" if was_active else "stop"
                        rollback_service = _run(
                            [systemctl, rollback_action, unit_name],
                            timeout=60 if was_active else 30,
                        )
                        service_status = "passed" if rollback_service.returncode == 0 else "failed"
                    except SystemdApplyError:
                        service_status = "failed"

        raise SystemdApplyError(
            f"Systemd change failed ({type(exc).__name__}); "
            f"temporary_cleanup={temporary_status}, restore={restore_status}, "
            f"manager_rollback={manager_status}, service_rollback={service_status}. "
            "Inspect the unit and service state before retrying."
        ) from exc

    return {
        "mode": "systemd-applied", "applied": True, "unit_name": unit_name,
        "unit_path": str(unit_path), "backup_path": str(backup) if backup else None,
        "verification": "passed", "manager_reload": "passed",
        "service_action": "restart" if was_active else "start",
        "enabled": enable, "service_user": user, "actor": actor,
        "application_code_executed_by_installer": False,
    }
