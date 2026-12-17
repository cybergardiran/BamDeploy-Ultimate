"""Coordinate release activation with a systemd service and HTTP readiness window.

This adapter is deliberately separate from host staging: it changes only the
managed current symlink and one explicitly named systemd unit.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from bamdeploy.health import check_http_health
from bamdeploy.releases import (
    ReleaseError,
    activate_release,
    rollback_release,
    verify_release,
)

_UNIT = re.compile(r"^[A-Za-z0-9_.@-]+\.service$")


class ServiceActivationError(ValueError):
    """Raised when service-aware release activation cannot be completed safely."""


def _run(command: list[str], *, timeout: int = 30) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(
            command, check=False, capture_output=True, text=True,
            timeout=timeout, shell=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ServiceActivationError(
            f"systemd command could not complete: {Path(command[0]).name}"
        ) from exc


def activate_release_with_systemd(
    site_root: str | Path,
    release_id: str,
    *,
    unit_name: str,
    health_url: str,
    apply: bool = False,
    approve_mutations: bool = False,
    readiness_timeout: float = 30.0,
    probe_interval: float = 1.0,
    request_timeout: float = 2.0,
) -> dict[str, Any]:
    """Switch current, restart/start the named unit, and roll back on failed readiness.

    Dry-run is the default. Apply requires root and an independent approval flag.
    A known previous release is mandatory so a failed service transition can roll back.
    """
    if not isinstance(unit_name, str) or not _UNIT.fullmatch(unit_name):
        raise ServiceActivationError("A simple systemd .service unit name is required.")
    if not isinstance(readiness_timeout, (int, float)) or isinstance(readiness_timeout, bool) or not 1 <= readiness_timeout <= 300:
        raise ServiceActivationError("Readiness timeout must be between 1 and 300 seconds.")
    if not isinstance(probe_interval, (int, float)) or isinstance(probe_interval, bool) or not 0.1 <= probe_interval <= 10:
        raise ServiceActivationError("Probe interval must be between 0.1 and 10 seconds.")
    if not isinstance(request_timeout, (int, float)) or isinstance(request_timeout, bool) or not 0.2 <= request_timeout <= 10:
        raise ServiceActivationError("HTTP request timeout must be between 0.2 and 10 seconds.")
    if apply and not approve_mutations:
        raise ServiceActivationError("--approve-mutations is required with --apply.")
    parsed_health = urlsplit(health_url)
    if (
        parsed_health.scheme not in {"http", "https"}
        or not parsed_health.hostname
        or parsed_health.username is not None
        or parsed_health.password is not None
        or parsed_health.fragment
    ):
        raise ServiceActivationError("Health URL must be HTTP(S), without credentials or fragment.")

    try:
        verification = verify_release(site_root, release_id)
    except ReleaseError as exc:
        raise ServiceActivationError(f"Candidate release verification failed: {exc}") from exc
    if not verification.get("valid"):
        raise ServiceActivationError("Candidate release verification failed: SHA-256 integrity mismatch.")

    root = Path(site_root).expanduser().resolve(strict=True)
    current = root / "current"
    if not current.is_symlink():
        raise ServiceActivationError("A previous active release is required for safe rollback.")
    raw_target = Path(current.readlink())
    if raw_target.is_absolute() or len(raw_target.parts) != 2 or raw_target.parts[0] != "releases":
        raise ServiceActivationError("Current symlink is outside the managed releases layout.")
    previous_release = raw_target.parts[1]
    try:
        previous_verification = verify_release(root, previous_release)
    except ReleaseError as exc:
        raise ServiceActivationError("Previous active release is invalid; rollback target cannot be trusted.") from exc
    if not previous_verification.get("valid"):
        raise ServiceActivationError("Previous active release failed SHA-256 integrity verification.")
    if previous_release == release_id:
        raise ServiceActivationError("Requested release is already active.")
    if not (root / "releases" / previous_release).is_dir():
        raise ServiceActivationError("Previous release is missing; rollback target is unavailable.")

    plan = {
        "mode": "systemd-release-activation-dry-run",
        "applied": False,
        "site_root": str(root),
        "candidate_release": release_id,
        "previous_release": previous_release,
        "unit_name": unit_name,
        "service_action": "restart-or-start",
        "readiness_timeout_seconds": float(readiness_timeout),
        "health_url": health_url,
        "rollback": "restore previous current symlink and previous service state on failure",
    }
    if not apply:
        return plan

    if os.geteuid() != 0:
        raise ServiceActivationError("Applying systemd-coordinated activation requires root.")
    systemctl = shutil.which("systemctl")
    if not systemctl:
        raise ServiceActivationError("systemctl is required; package installation is not attempted.")

    state = _run([systemctl, "is-active", "--quiet", unit_name], timeout=10)
    if state.returncode not in (0, 3):
        raise ServiceActivationError("Could not determine the current service state safely.")
    was_active = state.returncode == 0

    try:
        activate_release(root, release_id)
    except ReleaseError as exc:
        raise ServiceActivationError(f"Release switch was refused: {exc}") from exc

    action = "restart" if was_active else "start"
    try:
        started = _run([systemctl, action, unit_name], timeout=60)
        if started.returncode != 0:
            raise ServiceActivationError(f"systemctl {action} failed.")
        deadline = time.monotonic() + float(readiness_timeout)
        last_health: dict[str, Any] = {"healthy": False, "status": 0}
        while True:
            active = _run([systemctl, "is-active", "--quiet", unit_name], timeout=10)
            if active.returncode == 0:
                last_health = check_http_health(health_url, timeout=float(request_timeout))
                if last_health.get("healthy"):
                    return {
                        "mode": "systemd-release-activation-applied",
                        "applied": True,
                        "active_release": release_id,
                        "previous_release": previous_release,
                        "unit_name": unit_name,
                        "service_action": action,
                        "service_active": True,
                        "health": last_health,
                        "rolled_back": False,
                    }
            if time.monotonic() >= deadline:
                break
            time.sleep(min(float(probe_interval), max(0.0, deadline - time.monotonic())))
        raise ServiceActivationError(
            f"Readiness window expired; last service/HTTP probe did not pass (HTTP {last_health.get('status', 0)})."
        )
    except Exception as exc:  # noqa: BLE001 - any post-switch failure must trigger rollback
        rollback_status = "not-attempted"
        service_rollback_status = "not-attempted"
        try:
            rollback_release(
                root,
                expected_current_release=release_id,
                previous_release=previous_release,
            )
            rollback_status = "passed"
        except Exception:  # noqa: BLE001 - report rollback failure without masking the primary failure
            rollback_status = "failed"

        if rollback_status == "passed":
            try:
                rollback_action = "restart" if was_active else "stop"
                rollback_service = _run(
                    [systemctl, rollback_action, unit_name],
                    timeout=60 if was_active else 30,
                )
                service_rollback_status = (
                    "passed" if rollback_service.returncode == 0 else "failed"
                )
            except ServiceActivationError:
                service_rollback_status = "failed"

        raise ServiceActivationError(
            f"Service-aware activation failed ({type(exc).__name__}); "
            f"release_rollback={rollback_status}, "
            f"service_rollback={service_rollback_status}. "
            "Inspect service and current symlink before retrying."
        ) from exc
