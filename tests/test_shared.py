from pathlib import Path

import pytest

from bamdeploy.releases import initialize_release_layout
from bamdeploy.shared import link_shared_paths
from bamdeploy.releases import ReleaseError


def setup_site(tmp_path: Path) -> tuple[Path, Path]:
    root = tmp_path / "sites" / "example.test"
    initialize_release_layout(root)
    release = root / "releases" / "build-001"
    release.mkdir()
    return root, release


def test_links_shared_file_and_directory_without_copying(tmp_path):
    root, release = setup_site(tmp_path)
    env = root / "shared" / ".env"
    env.write_text("SECRET=kept", encoding="utf-8")
    uploads = root / "shared" / "public" / "uploads"
    uploads.mkdir(parents=True)
    (uploads / "photo.txt").write_text("persistent", encoding="utf-8")

    result = link_shared_paths(root, "build-001", [".env", "public/uploads"])

    assert result["linked"] == [".env", "public/uploads"]
    assert result["copied"] is False
    assert (release / ".env").is_symlink()
    assert (release / ".env").read_text(encoding="utf-8") == "SECRET=kept"
    assert (release / "public/uploads").is_symlink()
    assert (release / "public/uploads/photo.txt").read_text() == "persistent"
    assert env.read_text(encoding="utf-8") == "SECRET=kept"


@pytest.mark.parametrize("value", ["../outside", "/etc/passwd", "a/../../b", "a\\b", "C:/temp"])
def test_rejects_unsafe_shared_paths(tmp_path, value):
    root, _release = setup_site(tmp_path)
    with pytest.raises(ReleaseError):
        link_shared_paths(root, "build-001", [value])


def test_refuses_missing_shared_source_and_leaves_release_unchanged(tmp_path):
    root, release = setup_site(tmp_path)
    with pytest.raises(ReleaseError, match="does not exist"):
        link_shared_paths(root, "build-001", ["storage"])
    assert list(release.iterdir()) == []


def test_refuses_to_replace_release_content(tmp_path):
    root, release = setup_site(tmp_path)
    (root / "shared" / ".env").write_text("keep")
    (release / ".env").write_text("release-specific")
    with pytest.raises(ReleaseError, match="already exists"):
        link_shared_paths(root, "build-001", [".env"])
    assert (release / ".env").read_text() == "release-specific"


def test_refuses_symlink_inside_shared_tree(tmp_path):
    root, _release = setup_site(tmp_path)
    outside = tmp_path / "outside"
    outside.mkdir()
    (root / "shared" / "uploads").symlink_to(outside, target_is_directory=True)
    with pytest.raises(ReleaseError, match="Symlink component"):
        link_shared_paths(root, "build-001", ["uploads"])


def test_refuses_duplicate_paths(tmp_path):
    root, _release = setup_site(tmp_path)
    (root / "shared" / ".env").write_text("x")
    with pytest.raises(ReleaseError, match="Duplicate"):
        link_shared_paths(root, "build-001", [".env", ".env"])
