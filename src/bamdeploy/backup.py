"""Bounded filesystem backup archives and restore into a new directory.

Database engines are intentionally out of scope; no database commands are run.
"""
from __future__ import annotations

import os
import stat
import uuid
import zipfile
from pathlib import Path

from bamdeploy.archive import MAX_FILE_SIZE, MAX_TOTAL_SIZE, extract_zip_bounded, inspect_zip


class BackupError(ValueError):
    """Raised when a filesystem backup or restore is unsafe."""


def _real_parent(value: Path) -> Path:
    if not value.is_absolute():
        raise BackupError("Destination parent must be an absolute path.")
    current = Path(value.anchor)
    for part in value.parts[1:]:
        current /= part
        if current.is_symlink():
            raise BackupError("Destination parent contains a symlink component.")
    resolved = value.resolve(strict=True)
    if not resolved.is_dir():
        raise BackupError("Destination parent must be a real directory.")
    return resolved


def _real_directory(value: str | Path) -> Path:
    raw = Path(value).expanduser()
    if not raw.is_absolute():
        raise BackupError("Source and restore paths must be absolute.")
    current = Path(raw.anchor)
    for part in raw.parts[1:]:
        current /= part
        if current.is_symlink():
            raise BackupError("Path contains a symlink component.")
    resolved = raw.resolve(strict=True)
    if not resolved.is_dir() or resolved.is_symlink():
        raise BackupError("Path must be an existing real directory.")
    return resolved


def create_filesystem_backup(source: str | Path, destination: str | Path) -> dict:
    root = _real_directory(source)
    target = Path(destination).expanduser()
    if not target.is_absolute() or target.exists() or target.is_symlink():
        raise BackupError("Backup destination must be a new absolute file in an existing directory.")
    target_parent = _real_parent(target.parent)
    if target_parent == root or root in target_parent.parents:
        raise BackupError("Backup archive must be outside the source tree.")
    temporary = target.parent / f".{target.name}.{uuid.uuid4().hex}.tmp"
    total = 0
    count = 0
    try:
        with zipfile.ZipFile(temporary, "x", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
            for current, dirs, names in os.walk(root, followlinks=False):
                base = Path(current)
                for name in list(dirs):
                    item = base / name
                    if item.is_symlink() or not item.is_dir():
                        raise BackupError(f"Symlink or special directory rejected: {item}")
                for name in names:
                    item = base / name
                    info = item.lstat()
                    if not stat.S_ISREG(info.st_mode) or item.is_symlink():
                        raise BackupError(f"Non-regular file rejected: {item}")
                    if info.st_size > MAX_FILE_SIZE:
                        raise BackupError(f"File exceeds backup size limit: {item}")
                    total += info.st_size
                    if total > MAX_TOTAL_SIZE:
                        raise BackupError("Backup exceeds configured total size limit.")
                    archive.write(item, item.relative_to(root).as_posix())
                    count += 1
        check = inspect_zip(str(temporary))
        if not check["safe_to_extract"]:
            raise BackupError("Generated backup did not pass archive validation.")
        os.replace(temporary, target)
        os.chmod(target, 0o600)
        return {"backup": str(target), "files": count, "bytes": total, "verified": True,
                "note": "Filesystem files only. Database contents and external services are not included."}
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise


def restore_filesystem_backup(backup: str | Path, destination: str | Path) -> dict:
    archive = Path(backup).expanduser()
    if archive.is_symlink() or not archive.is_file():
        raise BackupError("Backup must be an existing regular non-symlink file.")
    target = Path(destination).expanduser()
    if not target.is_absolute() or target.exists() or target.is_symlink():
        raise BackupError("Restore destination must be a new absolute path in an existing directory.")
    _real_parent(target.parent)
    inspection = inspect_zip(str(archive))
    temporary = target.parent / f".{target.name}.{uuid.uuid4().hex}.restore"
    temporary.mkdir(mode=0o700)
    try:
        extracted = extract_zip_bounded(str(archive), str(temporary))
        os.replace(temporary, target)
    except BaseException:
        import shutil
        shutil.rmtree(temporary, ignore_errors=True)
        raise
    return {"restored_to": str(target), "files": extracted["files"], "bytes": extracted["bytes"],
            "archive_entries": inspection["entries"], "database_restored": False}
