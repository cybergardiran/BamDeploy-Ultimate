from pathlib import Path

import pytest

from bamdeploy.releases import (
    ReleaseError,
    activate_release,
    initialize_release_layout,
    rollback_release,
)


def site(tmp_path: Path) -> Path:
    root = tmp_path / "sites" / "example.test"
    initialize_release_layout(root)
    return root


def add_release(root: Path, release_id: str) -> Path:
    path = root / "releases" / release_id
    path.mkdir()
    (path / "marker.txt").write_text(release_id, encoding="utf-8")
    return path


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
