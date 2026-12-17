from __future__ import annotations

import subprocess
import zipfile
from pathlib import Path

import pytest

from bamdeploy.releases import activate_release, initialize_release_layout, stage_release_from_zip
from bamdeploy.service_activation import ServiceActivationError, activate_release_with_systemd


def _site(tmp_path: Path) -> Path:
    root = tmp_path / "srv" / "example.test"
    initialize_release_layout(root)
    for release_id in ("old", "new"):
        archive = tmp_path / f"{release_id}.zip"
        with zipfile.ZipFile(archive, "w") as bundle:
            bundle.writestr("index.html", release_id)
        stage_release_from_zip(root, archive, release_id)
    activate_release(root, "old")
    return root


def test_service_activation_dry_run_does_not_change_current(tmp_path):
    root = _site(tmp_path)
    result = activate_release_with_systemd(
        root, "new", unit_name="example.service", health_url="http://127.0.0.1/health"
    )
    assert result["applied"] is False
    assert result["previous_release"] == "old"
    assert (root / "current").readlink() == Path("releases/old")


def test_service_activation_requires_explicit_approval(tmp_path):
    root = _site(tmp_path)
    with pytest.raises(ServiceActivationError, match="approve-mutations"):
        activate_release_with_systemd(
            root, "new", unit_name="example.service",
            health_url="http://127.0.0.1/health", apply=True,
        )


@pytest.mark.parametrize("unit", ["../evil.service", "nginx", "a.service;id"])
def test_service_activation_rejects_unsafe_unit_name(tmp_path, unit):
    root = _site(tmp_path)
    with pytest.raises(ServiceActivationError, match="unit name"):
        activate_release_with_systemd(
            root, "new", unit_name=unit, health_url="http://127.0.0.1/health"
        )


def test_service_activation_refuses_tampered_candidate(tmp_path):
    root = _site(tmp_path)
    (root / "releases" / "new" / "index.html").write_text("tampered")
    with pytest.raises(ServiceActivationError, match="verification failed"):
        activate_release_with_systemd(
            root, "new", unit_name="example.service", health_url="http://127.0.0.1/health"
        )
    assert (root / "current").readlink() == Path("releases/old")
