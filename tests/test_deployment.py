from pathlib import Path

import pytest

from bamdeploy.deployment import DeploymentPlanError, create_deployment_plan


def project(tmp_path: Path) -> Path:
    source = tmp_path / "source"
    source.mkdir()
    (source / "package.json").write_text('{"name":"demo"}', encoding="utf-8")
    return source


def test_plan_is_read_only_and_describes_release_layout(tmp_path):
    source = project(tmp_path)
    target = tmp_path / "deploy" / "site"
    result = create_deployment_plan(source, target, "build-001")
    assert result["execution_mode"] == "plan-only"
    assert result["layout"]["release"] == str(target / "releases" / "build-001")
    assert not target.exists()
    assert "Node.js" in result["detected_stacks"]


@pytest.mark.parametrize("release_id", ["../escape", "", "two words", "/tmp/x"])
def test_rejects_unsafe_release_ids(tmp_path, release_id):
    with pytest.raises(DeploymentPlanError):
        create_deployment_plan(project(tmp_path), tmp_path / "deploy" / "site", release_id)


@pytest.mark.parametrize("target", [Path("/"), Path("/etc"), Path("/var"), Path("relative/site")])
def test_rejects_broad_or_relative_targets(tmp_path, target):
    with pytest.raises(DeploymentPlanError):
        create_deployment_plan(project(tmp_path), target, "r1")


def test_rejects_target_inside_source(tmp_path):
    source = project(tmp_path)
    with pytest.raises(DeploymentPlanError):
        create_deployment_plan(source, source / "deploy" / "site", "r1")


def test_rejects_symlink_component(tmp_path):
    source = project(tmp_path)
    real = tmp_path / "real"
    real.mkdir()
    alias = tmp_path / "alias"
    alias.symlink_to(real, target_is_directory=True)
    with pytest.raises(DeploymentPlanError, match="symlink"):
        create_deployment_plan(source, alias / "site", "r1")


def test_rejects_unknown_project(tmp_path):
    source = tmp_path / "empty"
    source.mkdir()
    with pytest.raises(DeploymentPlanError, match="No supported"):
        create_deployment_plan(source, tmp_path / "deploy" / "site", "r1")
