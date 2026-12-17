"""Read-only Ubuntu host readiness checks; never installs or changes packages."""
from __future__ import annotations

import platform
import shutil
from pathlib import Path
from typing import Any


def _os_release(path: Path = Path("/etc/os-release")) -> dict[str, str]:
    values: dict[str, str] = {}
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return values
    for line in lines:
        if "=" not in line or line.startswith("#"):
            continue
        key, value = line.split("=", 1)
        values[key] = value.strip().strip('"').strip("'")
    return values


def inspect_ubuntu_host(*, os_release_path: Path = Path("/etc/os-release"),
                        root_path: Path = Path("/")) -> dict[str, Any]:
    """Report compatibility and basic resources using read-only local probes."""
    release = _os_release(os_release_path)
    distro = release.get("ID", "").lower()
    version = release.get("VERSION_ID", "")
    supported = distro == "ubuntu" and version in {"22.04", "24.04"}
    disk = None
    try:
        usage = __import__("shutil").disk_usage(root_path)
        disk = {"total_bytes": usage.total, "free_bytes": usage.free}
    except OSError:
        disk = {"error": "unavailable"}
    mem_total_kb = None
    try:
        for line in Path("/proc/meminfo").read_text(encoding="ascii").splitlines():
            if line.startswith("MemTotal:"):
                mem_total_kb = int(line.split()[1])
                break
    except (OSError, ValueError, IndexError):
        pass
    return {
        "distribution": {"id": distro or None, "version": version or None,
                         "pretty_name": release.get("PRETTY_NAME"),
                         "supported_ci_baseline": supported},
        "architecture": platform.machine(),
        "package_tools": {
            "apt_get": shutil.which("apt-get"),
            "dpkg": shutil.which("dpkg"),
        },
        "resources": {"root_filesystem": disk, "memory_total_kb": mem_total_kb},
        "readiness": "supported-baseline" if supported else "unsupported-or-unknown",
        "safety": {
            "read_only": True, "packages_installed": False, "services_changed": False,
            "network_accessed": False,
            "note": "This is a preflight inventory, not a provisioning operation or production acceptance test.",
        },
    }
