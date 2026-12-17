"""Strict validation for review-only operation manifests.

This module establishes a validation boundary; it does not authorize or execute
privileged operations.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

from bamdeploy.operations import OperationKind


class ExecutionPolicyError(ValueError):
    """Raised when a manifest violates the typed operation policy."""


_EXPECTED_KINDS = (
    OperationKind.INITIALIZE_LAYOUT.value,
    OperationKind.STAGE_ARCHIVE.value,
    OperationKind.VERIFY_RELEASE.value,
    OperationKind.ACTIVATE_RELEASE.value,
    OperationKind.HTTP_HEALTH_CHECK.value,
)
_RELEASE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")


def _digest(manifest: dict[str, Any]) -> str:
    unsigned = {key: value for key, value in manifest.items() if key != "manifest_sha256"}
    encoded = json.dumps(unsigned, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _operation_id(kind: str, parameters: dict[str, Any]) -> str:
    encoded = json.dumps(
        {"kind": kind, "parameters": parameters},
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()[:16]


def _absolute_path(value: Any, label: str) -> Path:
    if not isinstance(value, str) or not value:
        raise ExecutionPolicyError(f"{label} must be a non-empty absolute path.")
    path = Path(value)
    if not path.is_absolute():
        raise ExecutionPolicyError(f"{label} must be absolute.")
    current = Path(path.anchor)
    for part in path.parts[1:]:
        current = current / part
        if current.is_symlink():
            raise ExecutionPolicyError(f"{label} contains a symlink component.")
    return path


def validate_review_manifest(
    manifest: dict[str, Any],
    *,
    allowed_site_roots: tuple[str | Path, ...] | None = None,
) -> dict[str, Any]:
    """Validate schema, digest, exact operation sequence and path boundaries."""
    if not isinstance(manifest, dict) or manifest.get("schema_version") != 1:
        raise ExecutionPolicyError("Unsupported manifest schema.")
    if manifest.get("mode") != "review-only":
        raise ExecutionPolicyError("Only review-only manifests are accepted.")
    if manifest.get("manifest_sha256") != _digest(manifest):
        raise ExecutionPolicyError("Manifest digest mismatch.")

    policy = manifest.get("policy")
    if not isinstance(policy, dict):
        raise ExecutionPolicyError("Manifest policy is missing.")
    required_policy = {
        "execution_enabled": False,
        "arbitrary_shell_allowed": False,
        "database_operations_included": False,
        "service_restart_included": False,
        "explicit_operator_approval_required": True,
    }
    if policy != required_policy:
        raise ExecutionPolicyError("Manifest policy does not match the safe review-only profile.")

    release_id = manifest.get("release_id")
    if not isinstance(release_id, str) or not _RELEASE_ID.fullmatch(release_id):
        raise ExecutionPolicyError("Invalid release ID.")

    operations = manifest.get("operations")
    if not isinstance(operations, list) or tuple(
        item.get("kind") for item in operations if isinstance(item, dict)
    ) != _EXPECTED_KINDS or len(operations) != len(_EXPECTED_KINDS):
        raise ExecutionPolicyError("Manifest operation sequence is not the supported exact sequence.")

    seen_ids: set[str] = set()
    for item, expected_kind in zip(operations, _EXPECTED_KINDS, strict=True):
        if not isinstance(item, dict) or item.get("kind") != expected_kind:
            raise ExecutionPolicyError("Malformed operation entry.")
        parameters = item.get("parameters")
        if not isinstance(parameters, dict):
            raise ExecutionPolicyError("Operation parameters must be an object.")
        operation_id = item.get("operation_id")
        if not isinstance(operation_id, str) or operation_id != _operation_id(expected_kind, parameters):
            raise ExecutionPolicyError("Operation ID does not match its typed parameters.")
        if operation_id in seen_ids:
            raise ExecutionPolicyError("Duplicate operation ID.")
        seen_ids.add(operation_id)
        if not isinstance(item.get("mutates_state"), bool) or not isinstance(item.get("approval_required"), bool):
            raise ExecutionPolicyError("Operation mutation and approval flags must be booleans.")
        if item["mutates_state"] and not item["approval_required"]:
            raise ExecutionPolicyError("Every mutating operation must require approval.")
        if not isinstance(item.get("preconditions"), (list, tuple)) or not all(
            isinstance(value, str) for value in item["preconditions"]
        ):
            raise ExecutionPolicyError("Operation preconditions must be a string list.")

    source = _absolute_path(manifest.get("source"), "Source")
    target = _absolute_path(manifest.get("target"), "Target")
    stage_parameters = operations[1]["parameters"]
    if stage_parameters.get("site_root") != str(target):
        raise ExecutionPolicyError("Stage target differs from the manifest target.")
    archive = _absolute_path(stage_parameters.get("archive"), "Archive")
    if archive.is_symlink() or not archive.is_file():
        raise ExecutionPolicyError("Archive must be an existing regular file.")
    if not source.is_dir():
        raise ExecutionPolicyError("Source must be an existing directory.")
    if (
        source != source.resolve(strict=True)
        or target != target.resolve(strict=False)
        or archive != archive.resolve(strict=True)
        or str(source) != manifest.get("source")
        or str(target) != manifest.get("target")
        or str(archive) != stage_parameters.get("archive")
    ):
        raise ExecutionPolicyError("Manifest paths must be canonical absolute paths without traversal components.")

    expected_parameters = (
        {"site_root": str(target)},
        {"site_root": str(target), "archive": str(archive), "release_id": release_id},
        {"site_root": str(target), "release_id": release_id},
        {"site_root": str(target), "release_id": release_id},
        {"release_path": str(target / "releases" / release_id), "requires_explicit_url": True},
    )
    expected_flags = (
        (True, True),
        (True, True),
        (False, False),
        (True, True),
        (False, False),
    )
    for item, parameters, flags in zip(operations, expected_parameters, expected_flags, strict=True):
        if item["parameters"] != parameters:
            raise ExecutionPolicyError("Operation parameters do not match the canonical deployment plan.")
        if (item["mutates_state"], item["approval_required"]) != flags:
            raise ExecutionPolicyError("Operation mutation/approval flags do not match policy.")

    if allowed_site_roots is not None:
        roots = tuple(Path(root).expanduser().resolve(strict=True) for root in allowed_site_roots)
        if not roots or not any(
            target == root or root in target.resolve(strict=False).parents for root in roots
        ):
            raise ExecutionPolicyError("Target is outside configured allowed site roots.")

    return {
        "valid": True,
        "mode": "review-only",
        "source": str(source),
        "target": str(target),
        "release_id": release_id,
        "operation_count": len(operations),
        "manifest_sha256": manifest["manifest_sha256"],
        "execution_performed": False,
    }
