"""Release content manifests and SHA-256 verification.

The manifest detects accidental or unauthorized content drift. Because it is stored
alongside the release, it is not a publisher signature or a trust anchor.
"""
from __future__ import annotations

import hashlib
import json
import os
import stat
from pathlib import Path, PurePosixPath

MANIFEST_NAME = ".bamdeploy-manifest.json"
CHUNK_SIZE = 1024 * 1024


class IntegrityError(ValueError):
    """Raised when release content cannot be safely measured or verified."""


def _safe_relative(raw: str) -> PurePosixPath:
    path = PurePosixPath(raw)
    if (
        not raw
        or path.is_absolute()
        or "\\" in raw
        or any(part in {"", ".", ".."} for part in raw.split("/"))
        or len(path.parts) > 30
    ):
        raise IntegrityError(f"Unsafe manifest path: {raw!r}")
    return path


def _hash_file(path: Path) -> tuple[int, str]:
    digest = hashlib.sha256()
    size = 0
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(path, flags)
    except OSError as exc:
        raise IntegrityError(f"Cannot safely open file: {path}") from exc
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            raise IntegrityError(f"Not a regular file: {path}")
        with os.fdopen(fd, "rb", closefd=False) as stream:
            while chunk := stream.read(CHUNK_SIZE):
                size += len(chunk)
                digest.update(chunk)
    finally:
        os.close(fd)
    return size, digest.hexdigest()


def _inventory(root: Path, shared_root: Path | None = None) -> dict[str, dict[str, int | str]]:
    if root.is_symlink() or not root.is_dir():
        raise IntegrityError("Release must be a real directory.")
    files: dict[str, dict[str, int | str]] = {}
    for current, dirs, names in os.walk(root, followlinks=False):
        base = Path(current)
        for name in list(dirs):
            item = base / name
            if item.is_symlink():
                if shared_root is None or not _is_shared_link(item, shared_root):
                    raise IntegrityError(f"Unexpected or unsafe symlink: {item}")
                dirs.remove(name)
                continue
            if not item.is_dir():
                raise IntegrityError(f"Unexpected non-directory entry: {item}")
        for name in names:
            item = base / name
            relative = item.relative_to(root).as_posix()
            if relative == MANIFEST_NAME:
                continue
            if item.is_symlink():
                if shared_root is None or not _is_shared_link(item, shared_root):
                    raise IntegrityError(f"Unexpected or unsafe symlink: {item}")
                continue
            size, digest = _hash_file(item)
            files[relative] = {"size": size, "sha256": digest}
    return dict(sorted(files.items()))


def _is_shared_link(path: Path, shared_root: Path) -> bool:
    try:
        target = path.resolve(strict=True)
        shared = shared_root.resolve(strict=True)
        target.relative_to(shared)
        return target.exists() and (target.is_file() or target.is_dir())
    except (OSError, ValueError):
        return False


def create_manifest(release_path: str | Path, source_archive: str | Path) -> dict:
    root = Path(release_path)
    archive = Path(source_archive)
    if archive.is_symlink() or not archive.is_file():
        raise IntegrityError("Source archive must be a regular file, not a symlink.")
    source_size, source_sha = _hash_file(archive)
    files = _inventory(root)
    manifest = {
        "schema": 1,
        "algorithm": "sha256",
        "source_archive": {"size": source_size, "sha256": source_sha},
        "files": files,
    }
    destination = root / MANIFEST_NAME
    if destination.exists() or destination.is_symlink():
        raise IntegrityError("Release manifest already exists.")
    temporary = root / f"{MANIFEST_NAME}.tmp"
    try:
        with temporary.open("x", encoding="utf-8") as stream:
            json.dump(manifest, stream, sort_keys=True, separators=(",", ":"))
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, destination)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise
    return {
        "manifest": MANIFEST_NAME,
        "files": len(files),
        "source_archive_sha256": source_sha,
    }


def verify_manifest(release_path: str | Path, shared_root: str | Path) -> dict:
    root = Path(release_path)
    manifest_path = root / MANIFEST_NAME
    if root.is_symlink() or not root.is_dir() or manifest_path.is_symlink():
        raise IntegrityError("Release or manifest path is unsafe.")
    try:
        raw = manifest_path.read_text(encoding="utf-8")
        manifest = json.loads(raw)
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise IntegrityError("Manifest is missing or invalid JSON.") from exc
    if (
        not isinstance(manifest, dict)
        or manifest.get("schema") != 1
        or manifest.get("algorithm") != "sha256"
        or not isinstance(manifest.get("files"), dict)
        or not isinstance(manifest.get("source_archive"), dict)
    ):
        raise IntegrityError("Unsupported or malformed manifest schema.")
    expected: dict[str, dict[str, int | str]] = {}
    for raw_path, record in manifest["files"].items():
        path = _safe_relative(raw_path)
        if not isinstance(record, dict):
            raise IntegrityError("Malformed file record.")
        size, digest = record.get("size"), record.get("sha256")
        if type(size) is not int or size < 0 or not isinstance(digest, str) or len(digest) != 64:
            raise IntegrityError("Malformed file size or SHA-256 value.")
        try:
            int(digest, 16)
        except ValueError as exc:
            raise IntegrityError("Malformed SHA-256 value.") from exc
        expected[path.as_posix()] = {"size": size, "sha256": digest}
    actual = _inventory(root, Path(shared_root))
    missing = sorted(set(expected) - set(actual))
    extra = sorted(set(actual) - set(expected))
    changed = sorted(
        path for path in set(expected) & set(actual)
        if expected[path] != actual[path]
    )
    return {
        "valid": not (missing or extra or changed),
        "files_expected": len(expected),
        "files_found": len(actual),
        "missing": missing,
        "extra": extra,
        "changed": changed,
        "source_archive_sha256": manifest["source_archive"].get("sha256"),
        "trust_note": "Manifest is stored with the release; verification detects drift but does not authenticate the publisher.",
    }
