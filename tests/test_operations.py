from __future__ import annotations

import json
import zipfile

import pytest

from bamdeploy.operations import OperationKind, create_execution_manifest


def _project(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    (source / "package.json").write_text(json.dumps({"name": "demo"}), encoding="utf-8")
    archive = tmp_path / "site.zip"
    with zipfile.ZipFile(archive, "w") as bundle:
        bundle.writestr("package.json", '{"name":"demo"}')
    return source, archive


def test_manifest_is_review_only_and_contains_typed_allowlisted_steps(tmp_path):
    source, archive = _project(tmp_path)
    target = tmp_path / "deploy" / "site"

    result = create_execution_manifest(source, target, "release-01", archive)

    assert result["mode"] == "review-only"
    assert result["policy"]["execution_enabled"] is False
    assert result["policy"]["arbitrary_shell_allowed"] is False
    assert [item["kind"] for item in result["operations"]] == [
        OperationKind.INITIALIZE_LAYOUT.value,
        OperationKind.STAGE_ARCHIVE.value,
        OperationKind.VERIFY_RELEASE.value,
        OperationKind.ACTIVATE_RELEASE.value,
        OperationKind.HTTP_HEALTH_CHECK.value,
    ]
    assert all(item["approval_required"] for item in result["operations"] if item["mutates_state"])
    assert not target.exists()
    assert len(result["manifest_sha256"]) == 64


def test_rejects_missing_archive(tmp_path):
    source, _archive = _project(tmp_path)
    with pytest.raises(FileNotFoundError):
        create_execution_manifest(source, tmp_path / "deploy" / "site", "r1", tmp_path / "missing.zip")


def test_operation_ids_are_stable(tmp_path):
    source, archive = _project(tmp_path)
    first = create_execution_manifest(source, tmp_path / "deploy" / "site", "r1", archive)
    second = create_execution_manifest(source, tmp_path / "deploy" / "site", "r1", archive)
    assert [x["operation_id"] for x in first["operations"]] == [
        x["operation_id"] for x in second["operations"]
    ]
