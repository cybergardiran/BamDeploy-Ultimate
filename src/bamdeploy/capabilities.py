"""Read-only host capability probes; never changes system state."""
from __future__ import annotations

import platform
import shutil
import subprocess
from pathlib import Path
from typing import Any


def _probe_binary(candidates: tuple[str, ...], version_args: tuple[str, ...]) -> dict[str, Any]:
    for candidate in candidates:
        executable = shutil.which(candidate)
        if not executable:
            continue
        result: dict[str, Any] = {
            "available": True,
            "binary": candidate,
            "path": executable,
            "version": None,
            "version_probe": "not_run",
        }
        try:
            completed = subprocess.run(
                [executable, *version_args],
                check=False,
                capture_output=True,
                text=True,
                timeout=3,
                shell=False,
            )
            output = (completed.stdout or completed.stderr).strip().splitlines()
            result["version"] = output[0][:240] if output else None
            result["version_probe"] = "success" if completed.returncode == 0 else "nonzero_exit"
        except (OSError, subprocess.TimeoutExpired):
            result["version_probe"] = "failed"
        return result
    return {"available": False, "binary": None, "path": None, "version": None, "version_probe": "not_found"}


def probe_host_capabilities() -> dict[str, Any]:
    """Report installed tool availability without invoking service/config mutations."""
    systemd = {
        "available": Path("/run/systemd/system").is_dir(),
        "binary": shutil.which("systemctl"),
        "version": None,
    }
    if systemd["binary"]:
        try:
            completed = subprocess.run(
                [systemd["binary"], "--version"],
                check=False,
                capture_output=True,
                text=True,
                timeout=3,
                shell=False,
            )
            lines = (completed.stdout or completed.stderr).strip().splitlines()
            systemd["version"] = lines[0][:240] if lines else None
        except (OSError, subprocess.TimeoutExpired):
            systemd["version"] = None

    php_candidates = (
        "php-fpm", "php-fpm8.4", "php-fpm8.3", "php-fpm8.2",
        "php-fpm8.1", "php-fpm8.0", "php-fpm7.4",
    )
    return {
        "platform": {
            "system": platform.system(),
            "release": platform.release(),
            "machine": platform.machine(),
            "python": platform.python_version(),
        },
        "service_manager": {"systemd": systemd},
        "web_servers": {
            "nginx": _probe_binary(("nginx",), ("-v",)),
            "apache": _probe_binary(("apache2", "httpd"), ("-v",)),
        },
        "php_fpm": _probe_binary(php_candidates, ("-v",)),
        "safety": {
            "read_only": True,
            "services_restarted": False,
            "configuration_changed": False,
            "package_managers_invoked": False,
            "note": "Presence/version probes only; configuration validity and service health are not assessed.",
        },
    }
