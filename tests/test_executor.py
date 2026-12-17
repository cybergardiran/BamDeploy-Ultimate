from __future__ import annotations

import json
import zipfile

import pytest

from bamdeploy.executor import SandboxExecutionError, execute_sandbox_manifest
from bamdeploy.operations import create_execution_manifest
from bamdeploy.signing import generate_ed25519_keypair, sign_archive


def _fixture(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    (source / "package.json").write_text('{"name":"sandbox-demo"}', encoding="utf-8")
    archive = tmp_path / "sandbox" / "site.zip"
    archive.parent.mkdir()
    with zipfile.ZipFile(archive, "w") as bundle:
        bundle.writestr("package.json", '{"name":"sandbox-demo"}')
    manifest = create_execution_manifest(source, tmp_path / "production-like" / "site", "test-r1", archive)
    return archive.parent, manifest


def test_dry_run_does_not_create_site_or_audit(tmp_path):
    sandbox, manifest = _fixture(tmp_path)

    result = execute_sandbox_manifest(manifest, sandbox)

    assert result["mode"] == "sandbox-dry-run"
    assert result["applied"] is False
    assert not (sandbox / "site").exists()
    assert not (sandbox / ".bamdeploy").exists()


def test_apply_stages_and_verifies_only_inside_sandbox(tmp_path):
    sandbox, manifest = _fixture(tmp_path)

    result = execute_sandbox_manifest(manifest, sandbox, apply=True, actor="operator-1")

    assert result["mode"] == "sandbox-applied"
    assert [item["status"] for item in result["results"]] == ["success"] * 3
    assert result["not_executed"] == [
        "activate_release",
        "http_health_check",
    ]
    assert (sandbox / "site" / "releases" / "test-r1" / "package.json").is_file()
    assert (sandbox / ".bamdeploy" / "audit.jsonl").is_file()
    records = [json.loads(line) for line in (sandbox / ".bamdeploy" / "audit.jsonl").read_text().splitlines()]
    assert len(records) == 3
    assert all(record["status"] == "success" for record in records)
    assert all("secret" not in json.dumps(record).lower() for record in records)


def test_manifest_checksum_tampering_is_rejected(tmp_path):
    sandbox, manifest = _fixture(tmp_path)
    manifest["release_id"] = "tampered"

    with pytest.raises(SandboxExecutionError, match="checksum"):
        execute_sandbox_manifest(manifest, sandbox)


def test_archive_outside_sandbox_is_rejected(tmp_path):
    sandbox, manifest = _fixture(tmp_path)
    external = tmp_path / "outside.zip"
    external.write_bytes((sandbox / "site.zip").read_bytes())
    manifest = create_execution_manifest(
        tmp_path / "source",
        tmp_path / "production-like" / "site",
        "test-r2",
        external,
    )

    with pytest.raises(SandboxExecutionError, match="inside the sandbox"):
        execute_sandbox_manifest(manifest, sandbox)


def test_symlink_sandbox_root_is_rejected(tmp_path):
    sandbox, manifest = _fixture(tmp_path)
    link = tmp_path / "sandbox-link"
    link.symlink_to(sandbox, target_is_directory=True)

    with pytest.raises(SandboxExecutionError, match="symlink"):
        execute_sandbox_manifest(manifest, link)


def test_apply_requires_valid_actor(tmp_path):
    sandbox, manifest = _fixture(tmp_path)

    with pytest.raises(SandboxExecutionError, match="Actor"):
        execute_sandbox_manifest(manifest, sandbox, apply=True, actor="bad\nactor")



def test_required_signature_blocks_unsigned_sandbox_staging(tmp_path):
    sandbox, manifest = _fixture(tmp_path)

    with pytest.raises(SandboxExecutionError, match="required"):
        execute_sandbox_manifest(manifest, sandbox, apply=True, require_signature=True)

    assert not (sandbox / "site").exists()


def test_valid_signature_is_verified_before_sandbox_staging(tmp_path):
    sandbox, manifest = _fixture(tmp_path)
    private_key = tmp_path / "private.pem"
    public_key = tmp_path / "public.pem"
    signature = tmp_path / "site.zip.sig"
    generate_ed25519_keypair(private_key, public_key)
    sign_archive(sandbox / "site.zip", private_key, signature)

    result = execute_sandbox_manifest(
        manifest, sandbox, apply=True, public_key=public_key,
        signature=signature, require_signature=True,
    )

    assert result["signature"]["valid"] is True
    assert result["applied"] is True


def test_tampered_archive_fails_signature_before_mutation(tmp_path):
    sandbox, manifest = _fixture(tmp_path)
    private_key = tmp_path / "private.pem"
    public_key = tmp_path / "public.pem"
    signature = tmp_path / "site.zip.sig"
    generate_ed25519_keypair(private_key, public_key)
    sign_archive(sandbox / "site.zip", private_key, signature)
    with zipfile.ZipFile(sandbox / "site.zip", "a") as bundle:
        bundle.writestr("tampered.txt", "changed")

    with pytest.raises(SandboxExecutionError, match="signature"):
        execute_sandbox_manifest(
            manifest, sandbox, apply=True, public_key=public_key,
            signature=signature, require_signature=True,
        )

    assert not (sandbox / "site").exists()
