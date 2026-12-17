"""Read-only release sealing to reduce accidental code mutation.

This is a filesystem permission boundary, not a cryptographic or kernel-enforced
immutable bit. The deployment account may be able to reverse it.
"""
from __future__ import annotations

import os
import stat
from pathlib import Path

from bamdeploy.releases import (
    ReleaseError,
    _release_id,
    _site_root,
    _validate_layout,
    verify_release,
)


def seal_release(site_root: str | Path, release_id: str) -> dict:
    """Remove write bits from release files/directories without touching shared data."""
    release_id = _release_id(release_id)
    root = _site_root(site_root)
    releases, _shared, _current = _validate_layout(root)
    candidate = releases / release_id
    if candidate.is_symlink() or not candidate.is_dir():
        raise ReleaseError("Release must exist as a real directory under releases/.")
    verification = verify_release(root, release_id)
    if not verification["valid"]:
        raise ReleaseError("Refusing to seal a release that fails integrity verification.")

    changed = 0
    # Bottom-up ensures directories become non-writable only after their children.
    for current, dirs, files in os.walk(candidate, topdown=False, followlinks=False):
        base = Path(current)
        for name in files:
            item = base / name
            if item.is_symlink():
                continue
            info = item.lstat()
            if not stat.S_ISREG(info.st_mode):
                raise ReleaseError(f"Unexpected non-regular release file: {item}")
            mode = stat.S_IMODE(info.st_mode)
            sealed = mode & ~0o222
            if sealed != mode:
                os.chmod(item, sealed, follow_symlinks=False)
                changed += 1
        for name in dirs:
            item = base / name
            if item.is_symlink():
                continue
            info = item.lstat()
            if not stat.S_ISDIR(info.st_mode):
                raise ReleaseError(f"Unexpected non-directory release entry: {item}")
            mode = stat.S_IMODE(info.st_mode)
            sealed = mode & ~0o222
            if sealed != mode:
                os.chmod(item, sealed, follow_symlinks=False)
                changed += 1

    info = candidate.lstat()
    mode = stat.S_IMODE(info.st_mode)
    sealed = mode & ~0o222
    if sealed != mode:
        os.chmod(candidate, sealed, follow_symlinks=False)
        changed += 1

    final = verify_release(root, release_id)
    if not final["valid"]:
        raise ReleaseError("Release integrity changed while sealing; investigate before activation.")
    return {
        "release_id": release_id,
        "sealed": True,
        "entries_changed": changed,
        "integrity_valid": True,
        "shared_data_modified": False,
        "note": "Write permission bits removed; this is not kernel-enforced immutability.",
    }
