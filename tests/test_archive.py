import stat
import zipfile

import pytest

from bamdeploy.archive import UnsafeArchiveError, extract_zip_bounded, inspect_zip


def test_inspects_zip_without_extracting(tmp_path):
    path = tmp_path / "ok.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("app/package.json", "{}")
    result = inspect_zip(str(path))
    assert result["safe_to_extract"] is True
    assert result["files"] == 1
    assert result["mode"] == "inspect-only"


@pytest.mark.parametrize("member", ["../escape.txt", "/etc/passwd", "a/../../escape", "C:/Windows/file"])
def test_rejects_unsafe_paths(tmp_path, member):
    path = tmp_path / "unsafe.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(member, "bad")
    with pytest.raises(UnsafeArchiveError):
        inspect_zip(str(path))


def test_rejects_duplicate_paths(tmp_path):
    path = tmp_path / "duplicate.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("app.txt", "one")
        archive.writestr("app.txt", "two")
    with pytest.raises(UnsafeArchiveError, match="Duplicate"):
        inspect_zip(str(path))


def test_rejects_symlink_entries(tmp_path):
    path = tmp_path / "link.zip"
    info = zipfile.ZipInfo("link")
    info.create_system = 3
    info.external_attr = (stat.S_IFLNK | 0o777) << 16
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(info, "target")
    with pytest.raises(UnsafeArchiveError, match="Special file"):
        inspect_zip(str(path))


def test_extracts_only_regular_files_and_reports_counts(tmp_path):
    path = tmp_path / "ok.zip"
    destination = tmp_path / "release"
    destination.mkdir()
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("app/package.json", "{}")
        archive.writestr("index.html", "hello")
    result = extract_zip_bounded(str(path), str(destination))
    assert result == {"files": 2, "bytes": 7, "executed": False}
    assert (destination / "app/package.json").read_text() == "{}"
    assert (destination / "index.html").read_text() == "hello"


def test_extraction_never_overwrites_existing_file(tmp_path):
    path = tmp_path / "collision.zip"
    destination = tmp_path / "release"
    destination.mkdir()
    (destination / "same.txt").write_text("keep")
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("same.txt", "replace")
    with pytest.raises(UnsafeArchiveError, match="overwrite"):
        extract_zip_bounded(str(path), str(destination))
    assert (destination / "same.txt").read_text() == "keep"
