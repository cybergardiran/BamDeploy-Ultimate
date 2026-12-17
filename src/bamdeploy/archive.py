"""Non-extracting ZIP safety inspection."""
from __future__ import annotations

import stat
import zipfile
from pathlib import PurePosixPath

MAX_ENTRIES = 20_000
MAX_TOTAL_SIZE = 2 * 1024 * 1024 * 1024
MAX_FILE_SIZE = 512 * 1024 * 1024
MAX_RATIO = 200


class UnsafeArchiveError(ValueError):
    """Raised when an archive violates the inspection policy."""


def inspect_zip(path: str) -> dict:
    try:
        archive = zipfile.ZipFile(path)
    except (OSError, zipfile.BadZipFile) as exc:
        raise UnsafeArchiveError(f"Cannot read ZIP archive: {exc}") from exc

    with archive:
        infos = archive.infolist()
        if len(infos) > MAX_ENTRIES:
            raise UnsafeArchiveError(f"Too many ZIP entries: {len(infos)}")

        total = files = directories = 0
        names: list[str] = []
        for info in infos:
            raw = info.filename
            normalized = raw.replace("\\", "/")
            member = PurePosixPath(normalized)
            mode = info.external_attr >> 16

            if not raw or normalized.startswith("/") or member.is_absolute():
                raise UnsafeArchiveError(f"Absolute or empty path rejected: {raw!r}")
            if any(part == ".." for part in normalized.split("/")):
                raise UnsafeArchiveError(f"Path traversal rejected: {raw!r}")
            if len(member.parts) > 30:
                raise UnsafeArchiveError(f"Excessive path depth rejected: {raw!r}")
            if stat.S_ISLNK(mode):
                raise UnsafeArchiveError(f"Symbolic link rejected: {raw!r}")
            if info.flag_bits & 0x1:
                raise UnsafeArchiveError(f"Encrypted entry rejected: {raw!r}")
            if info.file_size > MAX_FILE_SIZE:
                raise UnsafeArchiveError(f"File exceeds size limit: {raw!r}")

            total += info.file_size
            if total > MAX_TOTAL_SIZE:
                raise UnsafeArchiveError("Archive uncompressed size exceeds limit.")
            if info.file_size and info.compress_size == 0:
                raise UnsafeArchiveError(f"Invalid compression metadata: {raw!r}")
            if info.compress_size and info.file_size / info.compress_size > MAX_RATIO:
                raise UnsafeArchiveError(f"Compression ratio limit exceeded: {raw!r}")

            if info.is_dir():
                directories += 1
            else:
                files += 1
            names.append(raw)

        return {
            "mode": "inspect-only",
            "safe_to_extract": True,
            "entries": len(infos),
            "files": files,
            "directories": directories,
            "uncompressed_bytes": total,
            "sample_paths": names[:100],
            "warnings": ["Inspection only; archive contents were not extracted or executed."]
        }
