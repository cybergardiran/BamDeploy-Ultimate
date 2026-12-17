"""Constrained unprivileged host staging executor.

This is deliberately not a full production deployer: it can initialize a site
release layout, stage a signed archive and verify it. It cannot activate,
restart services, edit web-server configuration, run project scripts or touch DBs.
"""
from __future__ import annotations

import fcntl
import json
import os
import re
import stat
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from bamdeploy.execution_policy import ExecutionPolicyError, validate_review_manifest
from bamdeploy.releases import (
    ReleaseError,
    initialize_release_layout,
    stage_release_from_zip,
    verify_release,
)
from bamdeploy.signing import SignatureError, verify_archive_signature

_ACTOR = re.compile(r"^[A-Za-z0-9_.@-]{1,80}$")


class HostExecutionError(ValueError):
    """Raised when a constrained host execution request violates policy."""


def _real_path_without_symlinks(value: str | Path, *, strict: bool = True) -> Path:
    raw = Path(value).expanduser()
    if not raw.is_absolute():
        raise HostExecutionError("Configured paths must be absolute.")
    current = Path(raw.anchor)
    for part in raw.parts[1:]:
        current = current / part
        if current.is_symlink():
            raise HostExecutionError(f"Symlink path component is forbidden: {current}")
    try:
        return raw.resolve(strict=strict)
    except OSError as exc:
        raise HostExecutionError("Configured path cannot be resolved safely.") from exc


def _prepare_audit_directory(target: Path) -> Path:
    directory = target / ".bamdeploy"
    if directory.is_symlink():
        raise HostExecutionError("Audit directory cannot be a symlink.")
    if directory.exists() and not directory.is_dir():
        raise HostExecutionError("Audit path exists but is not a directory.")
    if directory.exists() and directory.stat().st_uid != os.geteuid():
        raise HostExecutionError("Audit directory must be owned by the deployment account.")
    directory.mkdir(mode=0o700, exist_ok=True)
    directory.chmod(0o700)
    return directory


def _audit(path: Path, record: dict[str, Any]) -> None:
    parent = path.parent
    if parent.is_symlink() or not parent.is_dir() or parent.stat().st_uid != os.geteuid():
        raise HostExecutionError("Audit directory is unsafe or not owned by the deployment account.")
    flags = os.O_WRONLY | os.O_APPEND | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(path, flags, 0o600)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise HostExecutionError("Audit file must be a regular file without hard links.")
        os.fchmod(fd, 0o600)
        fcntl.flock(fd, fcntl.LOCK_EX)
        payload = (json.dumps(record, sort_keys=True, separators=(",", ":")) + "\n").encode()
        os.write(fd, payload)
        os.fsync(fd)
    finally:
        os.close(fd)


def execute_host_staging(
    manifest: dict[str, Any],
    *,
    allowed_site_roots: tuple[str | Path, ...],
    public_key: str | Path,
    signature: str | Path,
    apply: bool = False,
    approve_mutations: bool = False,
    actor: str = "local-operator",
) -> dict[str, Any]:
    """Dry-run by default; apply only signed inactive staging as an unprivileged owner."""
    if os.geteuid() == 0:
        raise HostExecutionError("Host executor refuses to run as root; use a dedicated unprivileged deploy account.")
    if not _ACTOR.fullmatch(actor):
        raise HostExecutionError("Actor must be 1-80 safe ASCII characters.")
    if apply and not approve_mutations:
        raise HostExecutionError("Explicit --approve-mutations is required with --apply.")
    if not allowed_site_roots:
        raise HostExecutionError("At least one configured allowed site root is required.")

    roots = tuple(_real_path_without_symlinks(item, strict=True) for item in allowed_site_roots)
    if any(not item.is_dir() for item in roots):
        raise HostExecutionError("Every allowed site root must be an existing directory.")

    validation = validate_review_manifest(manifest, allowed_site_roots=roots)
    target = _real_path_without_symlinks(validation["target"], strict=True)
    if not target.is_dir() or target.stat().st_uid != os.geteuid():
        raise HostExecutionError("Target must be an existing directory owned by the unprivileged deploy account.")
    if not any(target == root or root in target.parents for root in roots):
        raise HostExecutionError("Target is outside configured allowed site roots.")
    archive = Path(manifest["operations"][1]["parameters"]["archive"])
    try:
        signature_result = verify_archive_signature(archive, public_key, signature)
    except (SignatureError, OSError) as exc:
        raise HostExecutionError("A valid artifact signature from the configured trusted key is mandatory.") from exc

    plan = [
        {"kind": "initialize_release_layout", "target": str(target)},
        {"kind": "stage_archive", "target": str(target), "release_id": validation["release_id"]},
        {"kind": "verify_release", "target": str(target), "release_id": validation["release_id"]},
    ]
    if not apply:
        return {
            "mode": "host-dry-run", "applied": False, "target": str(target),
            "signature": signature_result, "planned_operations": plan,
            "not_executed": ["activate_release", "http_health_check"],
            "note": "No files changed. Host execution is restricted to signed inactive staging and verification.",
        }

    audit = _prepare_audit_directory(target) / "audit.jsonl"
    operations = (
        ("initialize_release_layout", lambda: initialize_release_layout(target)),
        ("stage_archive", lambda: stage_release_from_zip(target, archive, validation["release_id"])),
        ("verify_release", lambda: verify_release(target, validation["release_id"])),
    )
    results = []
    for kind, action in operations:
        timestamp = datetime.now(UTC).isoformat()
        try:
            result = action()
            if kind == "verify_release" and not result.get("valid"):
                raise HostExecutionError("Staged release failed SHA-256 integrity verification.")
            _audit(audit, {
                "timestamp": timestamp, "actor": actor, "operation": kind,
                "status": "success", "release_id": validation["release_id"],
            })
            results.append({"operation": kind, "status": "success", "result": result})
        except Exception as exc:
            _audit(audit, {
                "timestamp": timestamp, "actor": actor, "operation": kind,
                "status": "failed", "error_type": type(exc).__name__,
                "release_id": validation["release_id"],
            })
            raise HostExecutionError(
                f"Host staging operation {kind} failed ({type(exc).__name__}); inspect the redacted audit log."
            ) from exc
    return {
        "mode": "host-staging-applied", "applied": True, "target": str(target),
        "results": results, "audit_log": str(audit), "signature": signature_result,
        "not_executed": ["activate_release", "http_health_check"],
        "note": "Only layout, signed inactive staging and integrity verification ran. No activation, shell, service or database operation ran.",
    }
