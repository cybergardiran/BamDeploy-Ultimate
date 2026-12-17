"""Filesystem primitives for release directories and atomic activation.

These functions operate only inside an explicitly supplied site root. They never
remove releases, execute project commands, or modify databases/services.
"""
from __future__ import annotations

import os
import re
import shutil
import uuid
from pathlib import Path
from zipfile import BadZipFile

from bamdeploy.archive import UnsafeArchiveError, extract_zip_bounded
from bamdeploy.health import HealthCheckError, check_http_health
from bamdeploy.integrity import IntegrityError, create_manifest, verify_manifest

_RELEASE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
_PROTECTED = {Path("/etc"), Path("/usr"), Path("/var"), Path("/home"), Path("/root")}


class ReleaseError(ValueError):
    """Raised when a release operation violates a safety invariant."""


def _release_id(value: str) -> str:
    if not _RELEASE_ID.fullmatch(value):
        raise ReleaseError("Invalid release ID.")
    return value


def _site_root(value: str | Path) -> Path:
    root = Path(value).expanduser()
    if not root.is_absolute():
        raise ReleaseError("Site root must be an absolute path.")
    current = Path(root.anchor)
    for part in root.parts[1:]:
        current = current / part
        if current.is_symlink():
            raise ReleaseError(f"Site root contains a symlink component: {current}")
    root = root.resolve(strict=False)
    if root == Path("/") or any(root == item or item in root.parents for item in _PROTECTED):
        raise ReleaseError("Site root is a protected system location.")
    if len(root.parts) < 3:
        raise ReleaseError("Site root is too broad.")
    if root.exists() and not root.is_dir():
        raise ReleaseError("Site root exists but is not a directory.")
    return root


def _layout(root: Path) -> tuple[Path, Path, Path]:
    return root / "releases", root / "shared", root / "current"


def _validate_layout(root: Path) -> tuple[Path, Path, Path]:
    releases, shared, current = _layout(root)
    if not root.is_dir() or root.is_symlink():
        raise ReleaseError("Release layout is not initialized safely.")
    for directory in (releases, shared):
        if directory.is_symlink() or (directory.exists() and not directory.is_dir()):
            raise ReleaseError(f"Unsafe release layout entry: {directory}")
        if not directory.is_dir():
            raise ReleaseError(f"Missing release layout directory: {directory}")
    return releases, shared, current


def initialize_release_layout(site_root: str | Path) -> dict[str, str]:
    """Create releases/ and shared/ without changing or deleting existing data."""
    root = _site_root(site_root)
    # Create one component at a time; refuse symlinks and non-directory collisions.
    if not root.exists():
        root.mkdir(parents=True, mode=0o755)
    if root.is_symlink() or not root.is_dir():
        raise ReleaseError("Site root is not a safe directory.")
    releases, shared, current = _layout(root)
    for directory in (releases, shared):
        if directory.is_symlink():
            raise ReleaseError(f"Refusing symlink layout entry: {directory}")
        directory.mkdir(mode=0o755, exist_ok=True)
        if not directory.is_dir():
            raise ReleaseError(f"Layout entry is not a directory: {directory}")
    if current.exists() and not current.is_symlink():
        raise ReleaseError("The current entry exists but is not a symlink; refusing to replace it.")
    return {"root": str(root), "releases": str(releases), "shared": str(shared), "current": str(current)}


def _current_release(releases: Path, current: Path) -> str | None:
    if not current.is_symlink():
        if current.exists():
            raise ReleaseError("Current entry is not a symlink.")
        return None
    raw = Path(os.readlink(current))
    if raw.is_absolute() or len(raw.parts) != 2 or raw.parts[0] != "releases":
        raise ReleaseError("Current symlink points outside the managed releases directory.")
    release_id = _release_id(raw.parts[1])
    target = releases / release_id
    if target.is_symlink() or not target.is_dir():
        raise ReleaseError("Current symlink target is missing or unsafe.")
    return release_id


def _atomic_switch(current: Path, release_id: str) -> None:
    temporary = current.parent / f".current-{uuid.uuid4().hex}.tmp"
    os.symlink(str(Path("releases") / release_id), temporary)
    try:
        os.replace(temporary, current)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise


def stage_release_from_zip(
    site_root: str | Path, archive_path: str | Path, release_id: str
) -> dict[str, str | int | bool]:
    """Safely extract a ZIP into a new, inactive release directory."""
    release_id = _release_id(release_id)
    root = _site_root(site_root)
    releases, _shared, _current = _validate_layout(root)
    source = Path(archive_path).expanduser()
    if source.is_symlink() or not source.is_file():
        raise ReleaseError("Archive must be an existing regular file, not a symlink.")
    destination = releases / release_id
    if destination.exists() or destination.is_symlink():
        raise ReleaseError("Release destination already exists; existing releases are never overwritten.")

    destination.mkdir(mode=0o755)
    try:
        result = extract_zip_bounded(str(source), str(destination))
    except (OSError, ValueError, BadZipFile, UnsafeArchiveError, IntegrityError) as exc:
        # This directory was created by this call; never remove a pre-existing release.
        if destination.is_dir() and not destination.is_symlink():
            shutil.rmtree(destination)
        raise ReleaseError(f"Release staging failed: {exc}") from exc

    try:
        integrity = create_manifest(destination, source)
    except (OSError, ValueError, IntegrityError) as exc:
        if destination.is_dir() and not destination.is_symlink():
            shutil.rmtree(destination)
        raise ReleaseError(f"Release integrity manifest creation failed: {exc}") from exc

    return {
        "release_id": release_id,
        "path": str(destination),
        "files": result["files"],
        "bytes": result["bytes"],
        "integrity": integrity,
        "active": False,
        "executed": False,
    }


def verify_release(site_root: str | Path, release_id: str) -> dict:
    """Verify staged release files against its SHA-256 manifest."""
    release_id = _release_id(release_id)
    root = _site_root(site_root)
    releases, shared, _current = _validate_layout(root)
    candidate = releases / release_id
    if candidate.is_symlink() or not candidate.is_dir():
        raise ReleaseError("Release must exist as a real directory under releases/.")
    try:
        return {"release_id": release_id, **verify_manifest(candidate, shared)}
    except (OSError, ValueError, IntegrityError) as exc:
        raise ReleaseError(f"Release verification failed: {exc}") from exc


def activate_release(site_root: str | Path, release_id: str) -> dict[str, str | None]:
    """Atomically point current at an already-staged release directory."""
    release_id = _release_id(release_id)
    root = _site_root(site_root)
    releases, _shared, current = _validate_layout(root)
    candidate = releases / release_id
    if candidate.is_symlink() or not candidate.is_dir():
        raise ReleaseError("Release must already exist as a real directory under releases/.")
    verification = verify_release(root, release_id)
    if not verification["valid"]:
        raise ReleaseError("Activation refused: release integrity verification failed.")
    previous = _current_release(releases, current)
    if previous == release_id:
        return {"active_release": release_id, "previous_release": previous, "changed": "false"}
    _atomic_switch(current, release_id)
    return {"active_release": release_id, "previous_release": previous, "changed": "true"}


def activate_with_healthcheck(
    site_root: str | Path,
    release_id: str,
    health_url: str,
    *,
    timeout: float = 5.0,
) -> dict:
    """Activate a verified release and automatically restore the prior release on failure.

    A prior active release is required so failure always has a known rollback target.
    """
    verification = verify_release(site_root, release_id)
    if not verification["valid"]:
        raise ReleaseError("Activation refused: release integrity verification failed.")
    root = _site_root(site_root)
    releases, _shared, current = _validate_layout(root)
    previous = _current_release(releases, current)
    if previous is None:
        raise ReleaseError("Health-guarded activation requires an existing active release for rollback.")
    activated = activate_release(root, release_id)
    if activated["active_release"] == previous:
        raise ReleaseError("Requested release is already active; no health-guarded switch was performed.")
    try:
        health = check_http_health(health_url, timeout=timeout)
    except HealthCheckError as exc:
        rollback_release(root, expected_current_release=release_id, previous_release=previous)
        raise ReleaseError(f"Health check configuration failed; previous release restored: {exc}") from exc
    if health["healthy"]:
        return {
            "active_release": release_id,
            "previous_release": previous,
            "health": health,
            "rolled_back": False,
        }
    rollback = rollback_release(
        root, expected_current_release=release_id, previous_release=previous
    )
    return {
        "active_release": previous,
        "failed_release": release_id,
        "health": health,
        "rolled_back": True,
        "rollback": rollback,
    }


def rollback_release(
    site_root: str | Path, *, expected_current_release: str, previous_release: str
) -> dict[str, str]:
    """Restore a prior release only if current still matches the failed activation."""
    expected = _release_id(expected_current_release)
    previous = _release_id(previous_release)
    root = _site_root(site_root)
    releases, _shared, current = _validate_layout(root)
    active = _current_release(releases, current)
    if active != expected:
        raise ReleaseError("Rollback refused: current release changed since the failed activation.")
    candidate = releases / previous
    if candidate.is_symlink() or not candidate.is_dir():
        raise ReleaseError("Previous release is missing or unsafe.")
    _atomic_switch(current, previous)
    return {"active_release": previous, "rolled_back_from": expected}
