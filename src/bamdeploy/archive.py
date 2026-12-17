"""ZIP safety inspection and bounded extraction."""
from __future__ import annotations

import re
import stat
import zipfile
from pathlib import PurePosixPath

MAX_ENTRIES = 20_000
MAX_TOTAL_SIZE = 2 * 1024 * 1024 * 1024
MAX_FILE_SIZE = 512 * 1024 * 1024
MAX_RATIO = 200
_CHUNK_SIZE = 1024 * 1024
_DRIVE_PREFIX = re.compile(r"^[A-Za-z]:")


class UnsafeArchiveError(ValueError):
    """Raised when an archive violates the inspection policy."""


def _validated_members(archive: zipfile.ZipFile) -> list[tuple[zipfile.ZipInfo, PurePosixPath]]:
    infos = archive.infolist()
    if len(infos) > MAX_ENTRIES:
        raise UnsafeArchiveError(f"Too many ZIP entries: {len(infos)}")

    total = 0
    seen: set[str] = set()
    members: list[tuple[zipfile.ZipInfo, PurePosixPath]] = []
    for info in infos:
        raw = info.filename
        normalized = raw.replace("\\", "/")
        member = PurePosixPath(normalized)
        mode = info.external_attr >> 16
        file_type = stat.S_IFMT(mode)

        if not raw or normalized.startswith("/") or member.is_absolute():
            raise UnsafeArchiveError(f"Absolute or empty path rejected: {raw!r}")
        if _DRIVE_PREFIX.match(normalized) or any(part in {"", ".", ".."} for part in normalized.rstrip("/").split("/")):
            raise UnsafeArchiveError(f"Non-canonical or traversing path rejected: {raw!r}")
        if len(member.parts) > 30:
            raise UnsafeArchiveError(f"Excessive path depth rejected: {raw!r}")
        if stat.S_ISLNK(mode) or (file_type and file_type not in {stat.S_IFREG, stat.S_IFDIR}):
            raise UnsafeArchiveError(f"Special file type rejected: {raw!r}")
        if info.flag_bits & 0x1:
            raise UnsafeArchiveError(f"Encrypted entry rejected: {raw!r}")
        if info.file_size > MAX_FILE_SIZE:
            raise UnsafeArchiveError(f"File exceeds size limit: {raw!r}")
        if info.is_dir() and info.file_size:
            raise UnsafeArchiveError(f"Directory entry has file data: {raw!r}")

        key = member.as_posix().rstrip("/")
        if key in seen:
            raise UnsafeArchiveError(f"Duplicate archive path rejected: {raw!r}")
        seen.add(key)

        total += info.file_size
        if total > MAX_TOTAL_SIZE:
            raise UnsafeArchiveError("Archive uncompressed size exceeds limit.")
        if info.file_size and info.compress_size == 0:
            raise UnsafeArchiveError(f"Invalid compression metadata: {raw!r}")
        if info.compress_size and info.file_size / info.compress_size > MAX_RATIO:
            raise UnsafeArchiveError(f"Compression ratio limit exceeded: {raw!r}")
        members.append((info, member))
    return members


def inspect_zip(path: str) -> dict:
    try:
        archive = zipfile.ZipFile(path)
    except (OSError, zipfile.BadZipFile) as exc:
        raise UnsafeArchiveError(f"Cannot read ZIP archive: {exc}") from exc

    with archive:
        members = _validated_members(archive)
        files = sum(not info.is_dir() for info, _ in members)
        directories = len(members) - files
        total = sum(info.file_size for info, _ in members)
        return {
            "mode": "inspect-only",
            "safe_to_extract": True,
            "entries": len(members),
            "files": files,
            "directories": directories,
            "uncompressed_bytes": total,
            "sample_paths": [info.filename for info, _ in members[:100]],
            "warnings": ["Inspection only; archive contents were not extracted or executed."],
        }


def extract_zip_bounded(archive_path: str, destination: str) -> dict:
    """Extract validated regular files into a caller-created empty directory."""
    from pathlib import Path

    root = Path(destination)
    if root.is_symlink() or not root.is_dir():
        raise UnsafeArchiveError("Extraction destination must be an existing real directory.")
    try:
        archive = zipfile.ZipFile(archive_path)
    except (OSError, zipfile.BadZipFile) as exc:
        raise UnsafeArchiveError(f"Cannot read ZIP archive: {exc}") from exc

    written_files = 0
    written_bytes = 0
    with archive:
        members = _validated_members(archive)
        for info, member in members:
            target = root.joinpath(*member.parts)
            try:
                target.relative_to(root)
            except ValueError as exc:
                raise UnsafeArchiveError(f"Path escaped extraction root: {info.filename!r}") from exc
            if info.is_dir():
                target.mkdir(parents=True, exist_ok=True)
                continue

            target.parent.mkdir(parents=True, exist_ok=True)
            if target.is_symlink() or target.exists():
                raise UnsafeArchiveError(f"Extraction would overwrite an existing path: {info.filename!r}")
            size = 0
            with archive.open(info, "r") as source, target.open("xb") as output:
                while True:
                    chunk = source.read(_CHUNK_SIZE)
                    if not chunk:
                        break
                    size += len(chunk)
                    written_bytes += len(chunk)
                    if size > MAX_FILE_SIZE or written_bytes > MAX_TOTAL_SIZE:
                        raise UnsafeArchiveError("Extracted data exceeded configured size limits.")
                    output.write(chunk)
            if size != info.file_size:
                raise UnsafeArchiveError(f"Extracted size mismatch: {info.filename!r}")
            written_files += 1

    return {"files": written_files, "bytes": written_bytes, "executed": False}
