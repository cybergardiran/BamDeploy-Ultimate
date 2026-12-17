"""Non-mutating deployment planning and destination validation."""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from pathlib import Path

from bamdeploy.scanner import scan_project

_RELEASE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
_FORBIDDEN_TARGETS = {Path("/"), Path("/etc"), Path("/usr"), Path("/var"), Path("/home"), Path("/root")}


class DeploymentPlanError(ValueError):
    """Raised when a deployment plan cannot be created safely."""


@dataclass(frozen=True)
class DeploymentPlan:
    source: str
    target: str
    release_id: str
    detected_stacks: tuple[str, ...]
    layout: dict[str, str]
    operations: tuple[str, ...]
    execution_mode: str
    warnings: tuple[str, ...]


def _validate_target(target: Path) -> Path:
    if not target.is_absolute():
        raise DeploymentPlanError("Deployment target must be an absolute path.")
    # Reject symlinks in every existing component instead of silently following them.
    current = Path(target.anchor)
    for part in target.parts[1:]:
        current = current / part
        if current.is_symlink():
            raise DeploymentPlanError(f"Target contains a symlink component: {current}")
    normalized = Path(target).resolve(strict=False)
    if any(normalized == item or (item != Path("/") and item in normalized.parents) for item in _FORBIDDEN_TARGETS):
        raise DeploymentPlanError("Target is too broad or points to a protected system directory.")
    if len(normalized.parts) < 3:
        raise DeploymentPlanError("Target is too broad or points to a protected system directory.")
    if normalized.exists() and not normalized.is_dir():
        raise DeploymentPlanError("Existing deployment target is not a directory.")
    return normalized


def create_deployment_plan(
    source: str | Path, target: str | Path, release_id: str
) -> dict:
    """Create a reviewable plan. This function never creates or changes files."""
    source_path = Path(source).expanduser().resolve(strict=True)
    if not source_path.is_dir():
        raise DeploymentPlanError("Source must be an existing project directory.")
    if not _RELEASE_ID.fullmatch(release_id):
        raise DeploymentPlanError("Release ID must be 1-64 safe ASCII letters, digits, dots, '_' or '-'.")
    target_path = _validate_target(Path(target).expanduser())
    target_resolved = target_path.resolve(strict=False)
    if target_resolved == source_path or source_path in target_resolved.parents:
        raise DeploymentPlanError("Deployment target cannot be the source directory or inside it.")
    if target_resolved in source_path.parents:
        raise DeploymentPlanError("Deployment target cannot contain the source directory.")

    report = scan_project(source_path)
    stacks = tuple(
        item["stack"] for item in report["findings"] if item["stack"] != "Unknown"
        and not item["stack"].endswith("warning")
    )
    if not stacks:
        raise DeploymentPlanError("No supported stack evidence found; manual review is required.")

    plan = DeploymentPlan(
        source=str(source_path),
        target=str(target_resolved),
        release_id=release_id,
        detected_stacks=stacks,
        layout={
            "releases": str(target_resolved / "releases"),
            "release": str(target_resolved / "releases" / release_id),
            "shared": str(target_resolved / "shared"),
            "current": str(target_resolved / "current"),
        },
        operations=(
            "PRECHECK: verify destination ownership, permissions and free space",
            "STAGE: copy validated source into a new release directory",
            "PRESERVE: link explicitly configured shared paths",
            "VERIFY: run configured build and health checks in a restricted environment",
            "ACTIVATE: atomically switch the current symlink after verification",
            "ROLLBACK: retain the previous current target for recovery",
        ),
        execution_mode="plan-only",
        warnings=(
            "No directories, files, symlinks, services or databases were modified.",
            "Build commands, health checks and shared paths are not inferred or executed.",
            "The deployment executor and rollback implementation are not yet available.",
        ),
    )
    return asdict(plan)
