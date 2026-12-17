import zipfile
from pathlib import Path

import pytest

from bamdeploy.releases import (
    ReleaseError,
    activate_release,
    activate_with_healthcheck,
    initialize_release_layout,
    stage_release_from_zip,
)


def staged(root: Path, tmp_path: Path, release_id: str, content: str) -> None:
    archive = tmp_path / f"{release_id}.zip"
    with zipfile.ZipFile(archive, "w") as bundle:
        bundle.writestr("index.html", content)
    stage_release_from_zip(root, archive, release_id)


def test_health_guarded_activation_keeps_new_release_when_healthy(tmp_path, monkeypatch):
    import bamdeploy.releases as releases

    root = tmp_path / "sites" / "example.test"
    initialize_release_layout(root)
    staged(root, tmp_path, "one", "old")
    staged(root, tmp_path, "two", "new")
    activate_release(root, "one")
    monkeypatch.setattr(
        releases,
        "check_http_health",
        lambda url, timeout: {"healthy": True, "status": 200, "url": url},
    )

    result = activate_with_healthcheck(root, "two", "https://example.test/health")

    assert result["rolled_back"] is False
    assert (root / "current").readlink().as_posix() == "releases/two"


def test_health_guarded_activation_rolls_back_on_unhealthy_response(tmp_path, monkeypatch):
    import bamdeploy.releases as releases

    root = tmp_path / "sites" / "example.test"
    initialize_release_layout(root)
    staged(root, tmp_path, "one", "old")
    staged(root, tmp_path, "two", "new")
    activate_release(root, "one")
    monkeypatch.setattr(
        releases,
        "check_http_health",
        lambda url, timeout: {"healthy": False, "status": 503, "url": url},
    )

    result = activate_with_healthcheck(root, "two", "https://example.test/health")

    assert result["rolled_back"] is True
    assert result["active_release"] == "one"
    assert (root / "current").readlink().as_posix() == "releases/one"
    assert (root / "releases/two/index.html").read_text() == "new"


def test_health_guarded_activation_requires_previous_release(tmp_path):
    root = tmp_path / "sites" / "example.test"
    initialize_release_layout(root)
    staged(root, tmp_path, "first", "new")

    with pytest.raises(ReleaseError, match="existing active release"):
        activate_with_healthcheck(root, "first", "https://example.test/health")
    assert not (root / "current").exists()
