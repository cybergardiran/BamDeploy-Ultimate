from __future__ import annotations

import json
import zipfile

import pytest

from bamdeploy.execution_policy import ExecutionPolicyError, validate_review_manifest
from bamdeploy.operations import create_execution_manifest


def _manifest(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    (source / "package.json").write_text(json.dumps({"name": "sample"}), encoding="utf-8")
    archive = tmp_path / "bundle.zip"
    with zipfile.ZipFile(archive, "w") as bundle:
        bundle.writestr("index.html", "ok")
    return create_execution_manifest(source, tmp_path / "sites" / "example", "release-01", archive)


def _redigest(manifest):
    import hashlib

    unsigned = {key: value for key, value in manifest.items() if key != "manifest_sha256"}
    raw = json.dumps(unsigned, sort_keys=True, separators=(",", ":")).encode()
    manifest["manifest_sha256"] = hashlib.sha256(raw).hexdigest()


def test_valid_review_manifest_passes(tmp_path):
    manifest = _manifest(tmp_path)
    result = validate_review_manifest(manifest)
    assert result["valid"] is True
    assert result["execution_performed"] is False
    assert result["operation_count"] == 5


def test_rejects_tampered_manifest_digest(tmp_path):
    manifest = _manifest(tmp_path)
    manifest["target"] = str(tmp_path / "outside")
    with pytest.raises(ExecutionPolicyError, match="digest"):
        validate_review_manifest(manifest)


def test_rejects_operation_parameter_tampering_even_with_recomputed_digest(tmp_path):
    manifest = _manifest(tmp_path)
    manifest["operations"][1]["parameters"]["site_root"] = str(tmp_path / "elsewhere")
    _redigest(manifest)
    with pytest.raises(ExecutionPolicyError, match="Operation ID"):
        validate_review_manifest(manifest)


def test_rejects_duplicate_operation_ids(tmp_path):
    manifest = _manifest(tmp_path)
    manifest["operations"][1]["operation_id"] = manifest["operations"][0]["operation_id"]
    _redigest(manifest)
    with pytest.raises(ExecutionPolicyError, match="Operation ID"):
        validate_review_manifest(manifest)


def test_rejects_mutation_without_approval(tmp_path):
    manifest = _manifest(tmp_path)
    manifest["operations"][0]["mutates_state"] = False
    _redigest(manifest)
    with pytest.raises(ExecutionPolicyError, match="approval"):
        validate_review_manifest(manifest)


def test_enforces_configured_site_root(tmp_path):
    manifest = _manifest(tmp_path)
    allowed = tmp_path / "allowed"
    allowed.mkdir()
    with pytest.raises(ExecutionPolicyError, match="outside"):
        validate_review_manifest(manifest, allowed_site_roots=(allowed,))


def test_rejects_symlink_component_in_target(tmp_path):
    manifest = _manifest(tmp_path)
    real = tmp_path / "real"
    real.mkdir()
    link = tmp_path / "linked"
    link.symlink_to(real, target_is_directory=True)
    manifest["target"] = str(link / "site")
    _redigest(manifest)
    with pytest.raises(ExecutionPolicyError, match="symlink"):
        validate_review_manifest(manifest)



def _rebuild_operation_id(operation):
    import hashlib

    raw = json.dumps(
        {"kind": operation["kind"], "parameters": operation["parameters"]},
        sort_keys=True,
        separators=(",", ":"),
    ).encode()
    operation["operation_id"] = hashlib.sha256(raw).hexdigest()[:16]


def test_rejects_rehashed_manifest_with_noncanonical_initialize_target(tmp_path):
    manifest = _manifest(tmp_path)
    manifest["operations"][0]["parameters"]["site_root"] = str(tmp_path / "other")
    _rebuild_operation_id(manifest["operations"][0])
    _redigest(manifest)
    with pytest.raises(ExecutionPolicyError, match="canonical deployment plan"):
        validate_review_manifest(manifest)


def test_rejects_rehashed_manifest_with_weakened_operation_approval(tmp_path):
    manifest = _manifest(tmp_path)
    manifest["operations"][0]["approval_required"] = False
    _redigest(manifest)
    with pytest.raises(ExecutionPolicyError, match="mutation/approval flags"):
        validate_review_manifest(manifest)


def test_rejects_noncanonical_traversal_path_even_when_digest_is_rebuilt(tmp_path):
    manifest = _manifest(tmp_path)
    manifest["target"] = str(tmp_path / "sites" / ".." / "sites" / "example")
    manifest["operations"][1]["parameters"]["site_root"] = manifest["target"]
    _rebuild_operation_id(manifest["operations"][1])
    _redigest(manifest)
    with pytest.raises(ExecutionPolicyError, match="canonical absolute paths"):
        validate_review_manifest(manifest)
