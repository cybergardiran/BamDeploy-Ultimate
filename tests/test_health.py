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


@pytest.mark.parametrize(
    "url",
    [
        "ftp://example.test/health",
        "https:///health",
        "https://user:pass@example.test/health",
        "https://example.test/health#fragment",
        "https://example.test:99999/health",
    ],
)
def test_rejects_invalid_health_urls(url):
    from bamdeploy.health import HealthCheckError, check_http_health

    with pytest.raises(HealthCheckError):
        check_http_health(url)


@pytest.mark.parametrize("timeout", [0, -1, 31, True])
def test_rejects_unsafe_timeout_values(timeout):
    from bamdeploy.health import HealthCheckError, check_http_health

    with pytest.raises(HealthCheckError):
        check_http_health("https://example.test/health", timeout=timeout)
