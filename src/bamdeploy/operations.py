"""Typed, review-only deployment operation manifests.

This module deliberately does not execute operations or accept shell commands.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any

from bamdeploy.deployment import create_deployment_plan


class OperationKind(StrEnum):
    INITIALIZE_LAYOUT = "initialize_release_layout"
    STAGE_ARCHIVE = "stage_archive"
    VERIFY_RELEASE = "verify_release"
    LINK_SHARED = "link_shared_paths"
    ACTIVATE_RELEASE = "activate_release"
    HTTP_HEALTH_CHECK = "http_health_check"
    ROLLBACK = "rollback"


@dataclass(frozen=True)
class Operation:
    operation_id: str
    kind: OperationKind
    parameters: dict[str, Any]
    mutates_state: bool
    approval_required: bool
    preconditions: tuple[str, ...]
    description: str


def _operation(
    kind: OperationKind,
    parameters: dict[str, Any],
    *,
    mutates: bool,
    approval: bool,
    preconditions: tuple[str, ...],
    description: str,
) -> Operation:
    canonical = json.dumps(
        {"kind": kind.value, "parameters": parameters},
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    operation_id = hashlib.sha256(canonical).hexdigest()[:16]
    return Operation(
        operation_id=operation_id,
        kind=kind,
        parameters=parameters,
        mutates_state=mutates,
        approval_required=approval,
        preconditions=preconditions,
        description=description,
    )


def create_execution_manifest(
    source: str | Path,
    target: str | Path,
    release_id: str,
    archive: str | Path,
) -> dict[str, Any]:
    """Build a typed operation manifest; no operation is run."""
    plan = create_deployment_plan(source, target, release_id)
    archive_path = Path(archive).expanduser().resolve(strict=True)
    if not archive_path.is_file():
        raise ValueError("Archive must be an existing regular file.")
    site_root = Path(plan["target"])
    release_path = site_root / "releases" / release_id

    operations = (
        _operation(
            OperationKind.INITIALIZE_LAYOUT,
            {"site_root": str(site_root)},
            mutates=True,
            approval=True,
            preconditions=("site root is approved and owned by the deployment account",),
            description="Create releases/ and shared/ if absent; preserve all existing content.",
        ),
        _operation(
            OperationKind.STAGE_ARCHIVE,
            {"site_root": str(site_root), "archive": str(archive_path), "release_id": release_id},
            mutates=True,
            approval=True,
            preconditions=("archive passes ZIP safety validation", "release ID does not already exist"),
            description="Extract validated archive into a new inactive release directory.",
        ),
        _operation(
            OperationKind.VERIFY_RELEASE,
            {"site_root": str(site_root), "release_id": release_id},
            mutates=False,
            approval=False,
            preconditions=("staged release exists", "integrity manifest exists"),
            description="Verify release contents against its SHA-256 manifest.",
        ),
        _operation(
            OperationKind.ACTIVATE_RELEASE,
            {"site_root": str(site_root), "release_id": release_id},
            mutates=True,
            approval=True,
            preconditions=("release verification passed", "rollback target exists", "operator approved activation"),
            description="Atomically switch current to the verified release; retain prior releases.",
        ),
        _operation(
            OperationKind.HTTP_HEALTH_CHECK,
            {"release_path": str(release_path), "requires_explicit_url": True},
            mutates=False,
            approval=False,
            preconditions=("explicit HTTP(S) health URL supplied by operator",),
            description="Check an explicit health endpoint; this manifest does not infer a URL.",
        ),
    )
    result = {
        "schema_version": 1,
        "mode": "review-only",
        "source": plan["source"],
        "target": plan["target"],
        "release_id": release_id,
        "operations": [asdict(item) | {"kind": item.kind.value} for item in operations],
        "policy": {
            "execution_enabled": False,
            "arbitrary_shell_allowed": False,
            "database_operations_included": False,
            "service_restart_included": False,
            "explicit_operator_approval_required": True,
        },
        "warnings": [
            "This is a review-only manifest. No filesystem, service, network or database operation was executed.",
            "Operation IDs are deterministic identifiers, not authorization tokens or signatures.",
            "Shared paths, build commands, health URLs, ownership and permissions require explicit configuration.",
        ],
    }
    canonical_result = json.dumps(result, sort_keys=True, separators=(",", ":")).encode("utf-8")
    result["manifest_sha256"] = hashlib.sha256(canonical_result).hexdigest()
    return result
