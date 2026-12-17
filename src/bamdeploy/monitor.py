"""Read-only one-shot service and HTTP health monitoring."""
from __future__ import annotations

import re
import shutil
import subprocess
from typing import Any

from bamdeploy.health import check_http_health


_UNIT = re.compile(r"^[A-Za-z0-9_.@:-]+\\.service$")


def monitor_service(
    unit_name: str,
    *,
    health_url: str | None = None,
    timeout: float = 5.0,
) -> dict[str, Any]:
    """Inspect one systemd unit and optional HTTP endpoint without mutations."""
    if not isinstance(unit_name, str) or not _UNIT.fullmatch(unit_name):
        raise ValueError("A valid explicit systemd .service unit name is required.")
    systemctl = shutil.which("systemctl")
    if not systemctl:
        service = {"available": False, "status": "systemctl-not-found"}
    else:
        try:
            result = subprocess.run(
                [systemctl, "is-active", unit_name],
                check=False,
                capture_output=True,
                text=True,
                timeout=5,
                shell=False,
            )
            state = (result.stdout or result.stderr).strip()[:80] or "unknown"
            service = {
                "available": True,
                "status": state,
                "active": result.returncode == 0 and state == "active",
            }
        except (OSError, subprocess.TimeoutExpired):
            service = {"available": True, "status": "probe-failed", "active": False}
    http = None
    if health_url is not None:
        http = check_http_health(health_url, timeout=timeout)
    healthy = bool(service.get("active")) and (http is None or bool(http["healthy"]))
    return {
        "unit": unit_name,
        "service": service,
        "http": http,
        "healthy": healthy,
        "mode": "read-only",
        "safety": {
            "services_changed": False,
            "configuration_changed": False,
            "packages_changed": False,
        },
    }
