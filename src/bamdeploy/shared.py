"""Explicit shared-storage linking for staged releases.

No data is copied, moved, deleted, or overwritten. Operators must populate
site_root/shared first, then request links for a specific inactive release.
"""
from __future__ import annotations

import os
from pathlib import Path, PurePosixPath

from bamdeploy.releases import ReleaseError, _release_id, _site_root, _validate_layout


def _relative_shared_path(value: str) -> PurePosixPath:
    if not value or "\\" in value or "\x00" in value or ":" in value:
        raise ReleaseError(f"Invalid shared path: {value!r}")
    raw_parts = value.split("/")
    path = PurePosixPath(value)
    if path.is_absolute() or any(part in {"", ".", ".."} for part in raw_parts):
        raise ReleaseError(f"Shared path must be a normalized relative path: {value!r}")
    return path


def _no_symlink_components(root: Path, relative: PurePosixPath) -> Path:
    current = root
    for part in relative.parts:
        current = current / part
        if current.is_symlink():
            raise ReleaseError(f"Symlink component is not allowed in shared paths: {current}")
    return current


def link_shared_paths(
    site_root: str | Path, release_id: str, paths: list[str]
) -> dict[str, object]:
    """Link explicitly selected existing shared paths into one staged release."""
    release_id = _release_id(release_id)
    root = _site_root(site_root)
    releases, shared, _current = _validate_layout(root)
    release = releases / release_id
    if release.is_symlink() or not release.is_dir():
        raise ReleaseError("Target release must exist as a real staged directory.")

    if not paths:
        raise ReleaseError("Specify at least one shared path.")
    normalized = [_relative_shared_path(item) for item in paths]
    if len({item.as_posix() for item in normalized}) != len(normalized):
        raise ReleaseError("Duplicate shared paths are not allowed.")

    planned: list[tuple[PurePosixPath, Path, Path]] = []
    for relative in normalized:
        source = _no_symlink_components(shared, relative)
        if not source.exists():
            raise ReleaseError(f"Shared source does not exist: {relative.as_posix()}")
        if not (source.is_file() or source.is_dir()):
            raise ReleaseError(f"Shared source must be a regular file or directory: {relative.as_posix()}")
        target = _no_symlink_components(release, relative)
        # A ZIP may have created a parent as a symlink only if the release was
        # modified outside BamDeploy; refuse every symlink component above.
        if target.exists() or target.is_symlink():
            raise ReleaseError(f"Release path already exists; refusing to replace: {relative.as_posix()}")
        planned.append((relative, source, target))

    created_links: list[Path] = []
    created_dirs: list[Path] = []
    try:
        for relative, source, target in planned:
            missing: list[Path] = []
            parent = target.parent
            while parent != release and not parent.exists():
                missing.append(parent)
                parent = parent.parent
            for directory in reversed(missing):
                directory.mkdir()
                created_dirs.append(directory)
            if parent.is_symlink() or not parent.is_dir():
                raise ReleaseError(f"Unsafe release parent directory: {parent}")
            link_target = os.path.relpath(source, target.parent)
            os.symlink(link_target, target, target_is_directory=source.is_dir())
            created_links.append(target)
    except BaseException:
        for link in reversed(created_links):
            link.unlink(missing_ok=True)
        for directory in reversed(created_dirs):
            try:
                directory.rmdir()
            except OSError:
                pass
        raise

    return {
        "release_id": release_id,
        "linked": [relative.as_posix() for relative, _source, _target in planned],
        "copied": False,
        "moved": False,
        "deleted": False,
        "active": (root / "current").is_symlink()
        and os.readlink(root / "current") == str(Path("releases") / release_id),
    }
