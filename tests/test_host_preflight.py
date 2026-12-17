from pathlib import Path

from bamdeploy.host_preflight import inspect_ubuntu_host


def test_supported_ubuntu_baseline_is_reported_without_mutation(tmp_path, monkeypatch):
    release = tmp_path / "os-release"
    release.write_text('ID=ubuntu\nVERSION_ID="24.04"\nPRETTY_NAME="Ubuntu 24.04 LTS"\n')
    monkeypatch.setattr("bamdeploy.host_preflight.shutil.which", lambda name: f"/usr/bin/{name}")
    report = inspect_ubuntu_host(os_release_path=release, root_path=tmp_path)
    assert report["distribution"]["supported_ci_baseline"] is True
    assert report["readiness"] == "supported-baseline"
    assert report["package_tools"]["apt_get"] == "/usr/bin/apt-get"
    assert report["safety"]["read_only"] is True
    assert report["safety"]["packages_installed"] is False


def test_non_ubuntu_is_not_marked_supported(tmp_path):
    release = tmp_path / "os-release"
    release.write_text('ID=debian\nVERSION_ID="12"\n')
    report = inspect_ubuntu_host(os_release_path=release, root_path=tmp_path)
    assert report["distribution"]["supported_ci_baseline"] is False
    assert report["readiness"] == "unsupported-or-unknown"


def test_missing_os_release_is_unknown(tmp_path):
    report = inspect_ubuntu_host(os_release_path=tmp_path / "missing", root_path=tmp_path)
    assert report["distribution"]["id"] is None
    assert report["readiness"] == "unsupported-or-unknown"
