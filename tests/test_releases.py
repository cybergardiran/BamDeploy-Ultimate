import zipfile
from pathlib import Path

import pytest

from bamdeploy.releases import (
    ReleaseError,
    activate_release,
    initialize_release_layout,
    rollback_release,
    stage_release_from_zip,
)


def site(tmp_path: Path) -> Path:
    root = tmp_path / "sites" / "example.test"
    initialize_release_layout(root)
    return root


def add_release(root: Path, release_id: str) -> Path:
    archive = root.parent / f"{release_id}.zip"
    with zipfile.ZipFile(archive, "w") as bundle:
        bundle.writestr("marker.txt", release_id)
    stage_release_from_zip(root, archive, release_id)
    return root / "releases" / release_id


def test_initialize_layout_is_idempotent_and_preserves_existing_data(tmp_path):
    root = site(tmp_path)
    marker = root / "shared" / "uploads.txt"
    marker.write_text("keep", encoding="utf-8")
    first = initialize_release_layout(root)
    second = initialize_release_layout(root)
    assert first == second
    assert marker.read_text(encoding="utf-8") == "keep"


def test_activate_release_uses_relative_symlink_and_keeps_old_release(tmp_path):
    root = site(tmp_path)
    old = add_release(root, "old")
    add_release(root, "new")
    activate_release(root, "old")
    result = activate_release(root, "new")
    assert result == {"active_release": "new", "previous_release": "old", "changed": "true"}
    assert (root / "current").is_symlink()
    assert (root / "current").readlink() == Path("releases/new")
    assert (root / "current" / "marker.txt").read_text(encoding="utf-8") == "new"
    assert (old / "marker.txt").read_text(encoding="utf-8") == "old"


def test_rollback_restores_previous_release_without_deleting_either(tmp_path):
    root = site(tmp_path)
    add_release(root, "one")
    add_release(root, "two")
    activate_release(root, "one")
    activate_release(root, "two")
    result = rollback_release(root, expected_current_release="two", previous_release="one")
    assert result == {"active_release": "one", "rolled_back_from": "two"}
    assert (root / "current").readlink() == Path("releases/one")
    assert (root / "releases/two").is_dir()


def test_rollback_refuses_to_overwrite_a_newer_activation(tmp_path):
    root = site(tmp_path)
    for name in ("one", "two", "three"):
        add_release(root, name)
    activate_release(root, "one")
    activate_release(root, "two")
    activate_release(root, "three")
    with pytest.raises(ReleaseError, match="changed"):
        rollback_release(root, expected_current_release="two", previous_release="one")


def test_refuses_to_replace_non_symlink_current(tmp_path):
    root = site(tmp_path)
    add_release(root, "one")
    (root / "current").mkdir()
    with pytest.raises(ReleaseError, match="not a symlink"):
        activate_release(root, "one")


def test_refuses_release_symlink_and_missing_release(tmp_path):
    root = site(tmp_path)
    target = tmp_path / "outside"
    target.mkdir()
    (root / "releases" / "linked").symlink_to(target, target_is_directory=True)
    with pytest.raises(ReleaseError):
        activate_release(root, "linked")
    with pytest.raises(ReleaseError):
        activate_release(root, "missing")


def test_refuses_unsafe_site_root(tmp_path):
    with pytest.raises(ReleaseError):
        initialize_release_layout(Path("/var/www"))


def test_stage_zip_creates_inactive_release_and_preserves_shared_data(tmp_path):
    root = site(tmp_path)
    shared = root / "shared" / "uploads"
    shared.mkdir()
    (shared / "keep.txt").write_text("persistent")
    archive = tmp_path / "site.zip"
    with zipfile.ZipFile(archive, "w") as bundle:
        bundle.writestr("index.html", "new site")
        bundle.writestr("assets/app.css", "body{}")

    result = stage_release_from_zip(root, archive, "build-001")
    assert result["active"] is False
    assert result["executed"] is False
    assert result["files"] == 2
    assert (root / "releases/build-001/index.html").read_text() == "new site"
    assert not (root / "current").exists()
    assert (shared / "keep.txt").read_text() == "persistent"


def test_stage_rejects_existing_release_without_modifying_it(tmp_path):
    root = site(tmp_path)
    existing = add_release(root, "build-001")
    archive = tmp_path / "site.zip"
    with zipfile.ZipFile(archive, "w") as bundle:
        bundle.writestr("index.html", "replacement")
    with pytest.raises(ReleaseError, match="already exists"):
        stage_release_from_zip(root, archive, "build-001")
    assert (existing / "marker.txt").read_text() == "build-001"


def test_stage_invalid_archive_cleans_only_new_incomplete_release(tmp_path):
    root = site(tmp_path)
    archive = tmp_path / "unsafe.zip"
    with zipfile.ZipFile(archive, "w") as bundle:
        bundle.writestr("../outside.txt", "bad")
    with pytest.raises(ReleaseError, match="staging failed"):
        stage_release_from_zip(root, archive, "bad-build")
    assert not (root / "releases/bad-build").exists()
    assert not (tmp_path / "outside.txt").exists()



def test_activation_refuses_tampered_release_without_switching_current(tmp_path):
    root = site(tmp_path)
    add_release(root, "good")
    add_release(root, "tampered")
    activate_release(root, "good")
    marker = root / "releases" / "tampered" / "marker.txt"
    marker.write_text("changed after staging", encoding="utf-8")

    with pytest.raises(ReleaseError, match="integrity"):
        activate_release(root, "tampered")

    assert (root / "current").readlink() == Path("releases/good")
