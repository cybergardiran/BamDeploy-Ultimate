import stat
import zipfile
from pathlib import Path

import pytest

from bamdeploy.immutability import seal_release
from bamdeploy.releases import ReleaseError, initialize_release_layout, stage_release_from_zip
from bamdeploy.shared import link_shared_paths


def _site(tmp_path: Path) -> Path:
    root = tmp_path / "var" / "www" / "example.test"
    initialize_release_layout(root)
    return root


def _archive(tmp_path: Path) -> Path:
    archive = tmp_path / "site.zip"
    with zipfile.ZipFile(archive, "w") as bundle:
        bundle.writestr("index.html", "release")
        bundle.writestr("bin/run.sh", "#!/bin/sh\necho ok\n")
    return archive


def test_seal_removes_write_bits_and_preserves_integrity(tmp_path):
    root = _site(tmp_path)
    stage_release_from_zip(root, _archive(tmp_path), "build-1")
    result = seal_release(root, "build-1")
    release = root / "releases" / "build-1"
    assert result["sealed"] is True
    assert result["integrity_valid"] is True
    assert stat.S_IMODE((release / "index.html").stat().st_mode) & 0o222 == 0
    assert stat.S_IMODE((release / "bin").stat().st_mode) & 0o222 == 0
    assert stat.S_IMODE(release.stat().st_mode) & 0o222 == 0


def test_seal_is_idempotent(tmp_path):
    root = _site(tmp_path)
    stage_release_from_zip(root, _archive(tmp_path), "build-1")
    first = seal_release(root, "build-1")
    second = seal_release(root, "build-1")
    assert first["sealed"] and second["sealed"]
    assert second["entries_changed"] == 0


def test_seal_refuses_invalid_release_without_changing_permissions(tmp_path):
    root = _site(tmp_path)
    stage_release_from_zip(root, _archive(tmp_path), "build-1")
    file = root / "releases" / "build-1" / "index.html"
    file.write_text("tampered")
    before = stat.S_IMODE(file.stat().st_mode)
    with pytest.raises(ReleaseError, match="integrity"):
        seal_release(root, "build-1")
    assert stat.S_IMODE(file.stat().st_mode) == before


def test_seal_does_not_change_shared_target(tmp_path):
    root = _site(tmp_path)
    shared = root / "shared" / "storage"
    shared.mkdir()
    (shared / "keep.txt").write_text("persistent")
    stage_release_from_zip(root, _archive(tmp_path), "build-1")
    link_shared_paths(root, "build-1", ["storage"])
    result = seal_release(root, "build-1")
    assert result["sealed"] is True
    assert (root / "releases" / "build-1" / "storage").is_symlink()
    assert stat.S_IMODE(shared.stat().st_mode) & 0o222
    assert (shared / "keep.txt").read_text() == "persistent"
