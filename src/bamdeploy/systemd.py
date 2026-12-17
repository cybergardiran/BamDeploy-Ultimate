"""Render-only systemd service unit generation with conservative input rules."""
from __future__ import annotations

import re
from pathlib import PurePosixPath


class SystemdUnitError(ValueError):
    """Raised when service unit inputs are unsafe or unsupported."""


_UNIT = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.@-]{0,62}\.service$")
_USER = re.compile(r"^[a-z_][a-z0-9_-]{0,31}$")
_EXEC = re.compile(r"^/[A-Za-z0-9_./-]+$")
_ARG = re.compile(r"^[A-Za-z0-9_./:@%+=,-]+$")


def _site_path(value: str, label: str) -> str:
    if not isinstance(value, str) or not value.startswith("/var/www/"):
        raise SystemdUnitError(f"{label} must be an absolute path under /var/www/.")
    path = PurePosixPath(value)
    if ".." in path.parts or path.as_posix() != value.rstrip("/") or len(path.parts) < 4:
        raise SystemdUnitError(f"{label} must be canonical and identify a site path.")
    return value.rstrip("/")


def render_systemd_unit(
    unit_name: str,
    *,
    user: str,
    group: str,
    working_directory: str,
    executable: str,
    arguments: tuple[str, ...] | list[str] = (),
    read_write_paths: tuple[str, ...] | list[str] = (),
    environment_file: str | None = None,
) -> dict:
    """Return a review-only unit file; never writes or controls systemd."""
    if not isinstance(unit_name, str) or not _UNIT.fullmatch(unit_name):
        raise SystemdUnitError("Unit name must be a simple .service name.")
    if not isinstance(user, str) or not _USER.fullmatch(user) or user == "root":
        raise SystemdUnitError("Service user must be a non-root local account name.")
    if not isinstance(group, str) or not _USER.fullmatch(group) or group == "root":
        raise SystemdUnitError("Service group must be a non-root local group name.")
    workdir = _site_path(working_directory, "Working directory")
    if PurePosixPath(workdir).name != "current":
        raise SystemdUnitError("Working directory must point to the site current/ release symlink.")
    if not isinstance(executable, str) or not _EXEC.fullmatch(executable) or ".." in PurePosixPath(executable).parts:
        raise SystemdUnitError("Executable must be a canonical absolute path.")
    if not isinstance(arguments, (tuple, list)) or not all(
        isinstance(arg, str) and _ARG.fullmatch(arg) for arg in arguments
    ):
        raise SystemdUnitError("Arguments must be individual safe tokens without whitespace or control characters.")
    if not isinstance(read_write_paths, (tuple, list)):
        raise SystemdUnitError("Read-write paths must be a list of site paths.")
    writable = sorted({_site_path(path, "Read-write path") for path in read_write_paths})
    site_root = str(PurePosixPath(workdir).parent)
    if any(path != site_root and not path.startswith(site_root + "/") for path in writable):
        raise SystemdUnitError("Read-write paths must remain inside the same site root.")
    if environment_file is not None:
        expected_prefix = f"/etc/bamdeploy/env/{unit_name.removesuffix('.service')}/"
        if (
            not isinstance(environment_file, str)
            or not environment_file.startswith(expected_prefix)
            or ".." in PurePosixPath(environment_file).parts
            or not environment_file.endswith(".env")
        ):
            raise SystemdUnitError("Environment file must be under the unit-specific /etc/bamdeploy/env directory.")
    command = " ".join((executable, *arguments))
    lines = [
        "[Unit]",
        f"Description=BamDeploy managed service {unit_name}",
        "After=network.target",
        "",
        "[Service]",
        "Type=simple",
        f"User={user}",
        f"Group={group}",
        f"WorkingDirectory={workdir}",
        f"ExecStart={command}",
        "Restart=on-failure",
        "RestartSec=5",
        "NoNewPrivileges=true",
        "PrivateTmp=true",
        "ProtectSystem=strict",
        "ProtectHome=true",
    ]
    if writable:
        lines.append(f"ReadWritePaths={' '.join(writable)}")
    if environment_file:
        lines.append(f"EnvironmentFile={environment_file}")
    lines.extend(["", "[Install]", "WantedBy=multi-user.target", ""])
    return {
        "mode": "systemd-render-only",
        "unit_name": unit_name,
        "config": "\n".join(lines),
        "applied": False,
        "warnings": [
            "Review executable, account, paths and application write requirements before installation.",
            "The named service account and environment file must be provisioned separately.",
            "This command does not write unit files, enable/start/restart services or change permissions.",
        ],
    }
