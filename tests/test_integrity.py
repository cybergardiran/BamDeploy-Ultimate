import zipfile
from pathlib import Path

from bamdeploy.releases import initialize_release_layout, stage_release_from_zip, verify_release


def make_site(tmp_path: Path) -> tuple[Path, Path]:
    root = tmp_path / "sites" / "example.test"
    initialize_release_layout(root)
    archive = tmp_path / "source.zip"
    with zipfile.ZipFile(archive, "w") as bundle:
        bundle.writestr("index.html", "original")
        bundle.writestr("assets/app.css", "body{}")
    stage_release_from_zip(root, archive, "build-001")
    return root, archive


def test_stage_writes_source_and_file_hash_manifest(tmp_path):
    root, archive = make_site(tmp_path)
    report = verify_release(root, "build-001")
    assert report["valid"] is True
    assert report["files_expected"] == 2
    assert report["source_archive_sha256"]
    assert (root / "releases/build-001/.bamdeploy-manifest.json").is_file()


def test_verification_detects_modified_file(tmp_path):
    root, _ = make_site(tmp_path)
    (root / "releases/build-001/index.html").write_text("tampered")
    report = verify_release(root, "build-001")
    assert report["valid"] is False
    assert report["changed"] == ["index.html"]


def test_verification_detects_missing_and_extra_files(tmp_path):
    root, _ = make_site(tmp_path)
    release = root / "releases/build-001"
    (release / "index.html").unlink()
    (release / "extra.txt").write_text("unexpected")
    report = verify_release(root, "build-001")
    assert report["valid"] is False
    assert report["missing"] == ["index.html"]
    assert report["extra"] == ["extra.txt"]


def test_verification_rejects_unexpected_symlink(tmp_path):
    root, _ = make_site(tmp_path)
    outside = tmp_path / "outside.txt"
    outside.write_text("outside")
    (root / "releases/build-001/evil-link").symlink_to(outside)
    import pytest
    from bamdeploy.releases import ReleaseError

    with pytest.raises(ReleaseError, match="unsafe symlink"):
        verify_release(root, "build-001")


def test_verification_allows_explicit_shared_link(tmp_path):
    root, _ = make_site(tmp_path)
    shared = root / "shared/.env"
    shared.write_text("APP_ENV=production")
    (root / "releases/build-001/.env").symlink_to(shared)
    report = verify_release(root, "build-001")
    assert report["valid"] is True


def test_verification_rejects_invalid_manifest(tmp_path):
    root, _ = make_site(tmp_path)
    manifest = root / "releases/build-001/.bamdeploy-manifest.json"
    manifest.write_text("{broken")
    from bamdeploy.releases import ReleaseError
    import pytest

    with pytest.raises(ReleaseError, match="verification failed"):
        verify_release(root, "build-001")
