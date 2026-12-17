"""Explicit, rollback-aware Nginx site installation.

The default mode is a dry-run. Applying requires root plus two independent
approval flags. Existing configuration is backed up before replacement.
"""
from __future__ import annotations

# ruff: noqa: I001 -- keep stdlib import groups explicit.

import os
import shutil
import stat
import subprocess
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from bamdeploy.webserver import render_nginx_site


NGINX_AVAILABLE = Path("/etc/nginx/sites-available")
NGINX_ENABLED = Path("/etc/nginx/sites-enabled")


class NginxApplyError(ValueError):
    """Raised when a live Nginx change cannot be performed safely."""


def _safe_directory(path: Path) -> None:
    if path.is_symlink() or not path.is_dir():
        raise NginxApplyError(f"Expected an existing real directory: {path}")
    if not os.access(path, os.W_OK | os.X_OK):
        raise NginxApplyError(f"Directory is not writable: {path}")


def _run(command: list[str], *, timeout: int = 30) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(
            command, check=False, capture_output=True, text=True,
            timeout=timeout, shell=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise NginxApplyError(f"Command could not complete: {Path(command[0]).name}") from exc


def _atomic_write(path: Path, content: str) -> None:
    temporary = path.parent / f".{path.name}.{uuid.uuid4().hex}.tmp"
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(temporary, flags, 0o640)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n", closefd=False) as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.fchmod(fd, 0o640)
    finally:
        os.close(fd)
    os.replace(temporary, path)
    dir_fd = os.open(path.parent, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
    try:
        os.fsync(dir_fd)
    finally:
        os.close(dir_fd)


def _restore_file(destination: Path, backup: Path | None) -> None:
    if backup is None:
        destination.unlink(missing_ok=True)
        return
    temporary = destination.parent / f".{destination.name}.{uuid.uuid4().hex}.restore"
    shutil.copy2(backup, temporary, follow_symlinks=False)
    os.replace(temporary, destination)


def apply_nginx_site(
    domain: str,
    document_root: str,
    *,
    mode: str = "static",
    upstream_host: str = "127.0.0.1",
    upstream_port: int | None = None,
    php_socket: str | None = None,
    certificate: str | None = None,
    private_key: str | None = None,
    apply: bool = False,
    approve_mutations: bool = False,
    replace_existing: bool = False,
    actor: str = "local-operator",
) -> dict[str, Any]:
    """Install a generated site, validate globally, then reload; restore on failure."""
    rendered = render_nginx_site(
        domain, document_root, mode=mode, upstream_host=upstream_host,
        upstream_port=upstream_port, php_socket=php_socket,
        certificate=certificate, private_key=private_key,
    )
    hostname = rendered["domain"]
    if not actor or len(actor) > 80 or any(not (c.isalnum() or c in "_.@-") for c in actor):
        raise NginxApplyError("Actor must contain 1-80 safe characters.")
    if apply and not approve_mutations:
        raise NginxApplyError("--approve-mutations is required with --apply.")
    available = NGINX_AVAILABLE
    enabled = NGINX_ENABLED
    config_path = available / hostname
    link_path = enabled / hostname
    if config_path.is_symlink() or (config_path.exists() and not config_path.is_file()):
        raise NginxApplyError("Existing Nginx config must be a regular non-symlink file.")
    if link_path.exists() and not link_path.is_symlink():
        raise NginxApplyError("Enabled-site entry exists but is not a symlink.")
    if link_path.is_symlink() and os.readlink(link_path) != f"../sites-available/{hostname}":
        raise NginxApplyError("Enabled-site symlink points somewhere else; refusing to replace it.")
    existed = config_path.is_file()
    if link_path.is_symlink() and not existed:
        raise NginxApplyError("Enabled-site symlink is dangling; repair it manually before deployment.")
    if existed and not replace_existing:
        raise NginxApplyError("Nginx config already exists; use --replace-existing to back it up and replace it.")
    plan = {
        "mode": "nginx-apply-dry-run", "applied": False, "domain": hostname,
        "config_path": str(config_path), "enabled_link": str(link_path),
        "will_backup_existing": existed, "will_validate": "nginx -t",
        "will_reload": "systemctl reload nginx",
        "actor": actor,
    }
    if not apply:
        return plan
    if os.geteuid() != 0:
        raise NginxApplyError("Applying Nginx configuration requires root; dry-run is available to any user.")
    _safe_directory(available)
    _safe_directory(enabled)
    nginx = shutil.which("nginx")
    systemctl = shutil.which("systemctl")
    if not nginx or not systemctl:
        raise NginxApplyError("Both nginx and systemctl binaries are required; package installation is not attempted.")
    active = _run([systemctl, "is-active", "--quiet", "nginx"], timeout=10)
    if active.returncode != 0:
        raise NginxApplyError("Nginx must already be active; BamDeploy will not start it.")
    backup: Path | None = None
    if existed:
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        backup = available / f".{hostname}.bamdeploy-{stamp}-{uuid.uuid4().hex[:8]}.bak"
        shutil.copy2(config_path, backup, follow_symlinks=False)
        os.chmod(backup, stat.S_IMODE(config_path.stat().st_mode) & 0o640)
    link_created = False
    try:
        _atomic_write(config_path, rendered["config"])
        if not link_path.is_symlink():
            os.symlink(f"../sites-available/{hostname}", link_path)
            link_created = True
        validation = _run([nginx, "-t"], timeout=30)
        if validation.returncode != 0:
            raise NginxApplyError("nginx -t rejected the candidate configuration.")
        reload_result = _run([systemctl, "reload", "nginx"], timeout=30)
        if reload_result.returncode != 0:
            raise NginxApplyError("systemctl reload nginx failed.")
    except Exception as exc:
        # Keep rollback best-effort but report each recovery stage independently.
        # A failed restore must never be described as a successful restoration.
        restore_status = "passed"
        link_status = "not-needed"
        validation_status = "not-run"
        reload_status = "not-run"
        try:
            _restore_file(config_path, backup)
        except OSError:
            restore_status = "failed"
        if link_created:
            try:
                link_path.unlink(missing_ok=True)
                link_status = "passed"
            except OSError:
                link_status = "failed"
        if restore_status == "passed" and link_status != "failed":
            try:
                rollback_validation = _run([nginx, "-t"], timeout=30)
                validation_status = "passed" if rollback_validation.returncode == 0 else "failed"
                if rollback_validation.returncode == 0:
                    rollback_reload = _run([systemctl, "reload", "nginx"], timeout=30)
                    reload_status = "passed" if rollback_reload.returncode == 0 else "failed"
            except NginxApplyError:
                validation_status = "failed"
        raise NginxApplyError(
            f"Nginx change failed ({type(exc).__name__}); "
            f"restore={restore_status}, link_cleanup={link_status}, "
            f"rollback_validation={validation_status}, rollback_reload={reload_status}. "
            "Inspect the Nginx config and service state before retrying."
        ) from exc
    return {
        "mode": "nginx-applied", "applied": True, "domain": hostname,
        "config_path": str(config_path), "enabled_link": str(link_path),
        "backup_path": str(backup) if backup else None,
        "validation": "passed", "reload": "passed", "actor": actor,
        "package_installation_attempted": False,
    }
