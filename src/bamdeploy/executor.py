"""Experimental sandbox-only executor for a deliberately small operation subset.

This executor is not a production deployment engine. It requires an existing,
operator-created sandbox root and never activates a release or invokes a shell.
"""
from __future__ import annotations

import fcntl
import hashlib
import json
import os
import re
import stat
from datetime import UTC, datetime
from pathlib import Path

from bamdeploy.operations import OperationKind
from bamdeploy.signing import SignatureError, verify_archive_signature
from bamdeploy.releases import (
    initialize_release_layout,
    stage_release_from_zip,
    verify_release,
)

_ALLOWED = (
    OperationKind.INITIALIZE_LAYOUT.value,
    OperationKind.STAGE_ARCHIVE.value,
    OperationKind.VERIFY_RELEASE.value,
)
_ACTOR = re.compile(r"^[A-Za-z0-9_.@-]{1,80}$")


class SandboxExecutionError(ValueError):
    """Raised when a sandbox execution request violates policy."""


def _canonical_digest(payload: dict) -> str:
    unsigned = {key: value for key, value in payload.items() if key != "manifest_sha256"}
    raw = json.dumps(unsigned, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _safe_existing_directory(value: str | Path) -> Path:
    raw = Path(value).expanduser()
    if not raw.is_absolute():
        raise SandboxExecutionError("Sandbox root must be an absolute path.")
    current = Path(raw.anchor)
    for part in raw.parts[1:]:
        current = current / part
        if current.is_symlink():
            raise SandboxExecutionError(f"Sandbox path contains a symlink: {current}")
    resolved = raw.resolve(strict=True)
    if resolved.is_symlink() or not resolved.is_dir():
        raise SandboxExecutionError("Sandbox root must be an existing real directory.")
    return resolved


def _inside(path: Path, root: Path) -> Path:
    resolved = path.resolve(strict=True)
    try:
        relative = resolved.relative_to(root)
    except ValueError as exc:
        raise SandboxExecutionError("Archive must be located inside the sandbox root.") from exc
    if path.is_symlink() or not resolved.is_file():
        raise SandboxExecutionError("Archive must be a regular, non-symlink file.")
    return relative


def _audit(audit_path: Path, record: dict) -> None:
    if audit_path.parent.is_symlink():
        raise SandboxExecutionError("Audit directory cannot be a symlink.")
    audit_path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if audit_path.parent.is_symlink() or not audit_path.parent.is_dir():
        raise SandboxExecutionError("Audit directory is unsafe.")
    flags = os.O_WRONLY | os.O_APPEND | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(audit_path, flags, 0o600)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise SandboxExecutionError("Audit destination must be a regular file without hard links.")
        os.fchmod(fd, 0o600)
        fcntl.flock(fd, fcntl.LOCK_EX)
        data = (json.dumps(record, sort_keys=True, separators=(",", ":")) + "\n").encode()
        os.write(fd, data)
        os.fsync(fd)
    finally:
        os.close(fd)


def execute_sandbox_manifest(
    manifest: dict,
    sandbox_root: str | Path,
    *,
    apply: bool = False,
    actor: str = "local-operator",
    public_key: str | Path | None = None,
    signature: str | Path | None = None,
    require_signature: bool = False,
) -> dict:
    """Dry-run by default; apply only layout, archive staging and verification."""
    if not isinstance(manifest, dict) or manifest.get("schema_version") != 1:
        raise SandboxExecutionError("Unsupported operation manifest.")
    if manifest.get("manifest_sha256") != _canonical_digest(manifest):
        raise SandboxExecutionError("Manifest checksum mismatch.")
    if manifest.get("mode") != "review-only":
        raise SandboxExecutionError("Only review-only manifests are accepted.")
    if not _ACTOR.fullmatch(actor):
        raise SandboxExecutionError("Actor must be 1-80 safe ASCII characters.")

    operations = manifest.get("operations")
    if not isinstance(operations, list) or not operations:
        raise SandboxExecutionError("Manifest has no operations.")
    kinds = [item.get("kind") for item in operations if isinstance(item, dict)]
    if len(kinds) != len(operations) or kinds[:3] != list(_ALLOWED):
        raise SandboxExecutionError("Manifest must begin with the three supported sandbox operations.")
    if any(kind not in {item.value for item in OperationKind} for kind in kinds):
        raise SandboxExecutionError("Manifest contains an unknown operation kind.")

    root = _safe_existing_directory(sandbox_root)
    archive_value = next(
        (item.get("parameters", {}).get("archive") for item in operations
         if item.get("kind") == OperationKind.STAGE_ARCHIVE.value),
        None,
    )
    if not isinstance(archive_value, str):
        raise SandboxExecutionError("Manifest does not specify an archive.")
    archive_path = Path(archive_value).expanduser()
    archive_relative = _inside(archive_path, root)
    if require_signature and (public_key is None or signature is None):
        raise SandboxExecutionError("A trusted public key and detached signature are required.")
    if (public_key is None) != (signature is None):
        raise SandboxExecutionError("Public key and detached signature must be supplied together.")
    signature_result = None
    if public_key is not None and signature is not None:
        try:
            signature_result = verify_archive_signature(archive_path, public_key, signature)
        except (SignatureError, OSError) as exc:
            raise SandboxExecutionError("Archive signature verification failed.") from exc
    if archive_relative.parts[0] in {"site", ".bamdeploy"}:
        raise SandboxExecutionError("Archive must be outside the managed site and audit directories.")
    site_root = root / "site"
    if site_root.is_symlink():
        raise SandboxExecutionError("Sandbox site path cannot be a symlink.")
    if site_root.exists() and not site_root.is_dir():
        raise SandboxExecutionError("Sandbox site path is not a directory.")

    release_id = manifest.get("release_id")
    if not isinstance(release_id, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", release_id):
        raise SandboxExecutionError("Invalid release ID.")

    plan = [
        {"kind": _ALLOWED[0], "target": "site"},
        {"kind": _ALLOWED[1], "target": "site", "archive": archive_relative.as_posix(), "release_id": release_id},
        {"kind": _ALLOWED[2], "target": "site", "release_id": release_id},
    ]
    if not apply:
        return {
            "mode": "sandbox-dry-run",
            "applied": False,
            "sandbox_root": str(root),
            "planned_operations": plan,
            "signature": signature_result,
            "not_executed": kinds[3:],
            "note": "Dry run only. Pass --apply to stage inside this sandbox; activation is never supported here.",
        }

    audit_path = root / ".bamdeploy" / "audit.jsonl"
    results = []
    actions = (
        lambda: initialize_release_layout(site_root),
        lambda: stage_release_from_zip(site_root, archive_path, release_id),
        lambda: verify_release(site_root, release_id),
    )
    for index, (operation, action) in enumerate(zip(operations[:3], actions, strict=True)):
        timestamp = datetime.now(UTC).isoformat()
        try:
            result = action()
            if index == 2 and not result.get("valid"):
                raise SandboxExecutionError("Staged release failed integrity verification.")
            record = {
                "timestamp": timestamp,
                "actor": actor,
                "operation_id": operation.get("operation_id"),
                "kind": operation.get("kind"),
                "status": "success",
                "target": "site",
                "release_id": release_id,
            }
            _audit(audit_path, record)
            results.append({"kind": operation["kind"], "status": "success", "result": result})
        except Exception as exc:
            record = {
                "timestamp": timestamp,
                "actor": actor,
                "operation_id": operation.get("operation_id"),
                "kind": operation.get("kind"),
                "status": "failed",
                "target": "site",
                "release_id": release_id,
                "error_type": type(exc).__name__,
            }
            _audit(audit_path, record)
            raise SandboxExecutionError(
                f"Sandbox operation {operation.get('kind')} failed ({type(exc).__name__}); see redacted audit record."
            ) from exc

    return {
        "mode": "sandbox-applied",
        "applied": True,
        "sandbox_root": str(root),
        "results": results,
        "not_executed": kinds[3:],
        "audit_log": str(audit_path),
        "signature": signature_result,
        "note": "Only layout, inactive staging and integrity verification ran. No activation, shell, service or database operation ran.",
    }
