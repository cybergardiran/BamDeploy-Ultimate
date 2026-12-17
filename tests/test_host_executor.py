from __future__ import annotations

# ruff: noqa: I001 -- keep explicit package imports grouped for these monkeypatch tests.

import json
import os
import zipfile

import pytest

from bamdeploy.host_executor import HostExecutionError, execute_host_staging
from bamdeploy.operations import create_execution_manifest
from bamdeploy.signing import generate_ed25519_keypair, sign_archive
from bamdeploy.releases import activate_release, initialize_release_layout, stage_release_from_zip
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread


pytestmark = pytest.mark.skipif(
    os.name != "posix", reason="host executor requires POSIX filesystem semantics"
)


def _fixture(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    (source / "package.json").write_text('{"name":"host-stage-demo"}', encoding="utf-8")
    archive = tmp_path / "artifact.zip"
    with zipfile.ZipFile(archive, "w") as bundle:
        bundle.writestr("package.json", '{"name":"host-stage-demo"}')
        bundle.writestr("index.html", "safe staged content")
    allowed = tmp_path / "allowed-sites"
    allowed.mkdir()
    target = allowed / "example.test"
    target.mkdir()
    manifest = create_execution_manifest(source, target, "host-r1", archive)
    private_key = tmp_path / "signing-private.pem"
    public_key = tmp_path / "trusted-public.pem"
    signature = tmp_path / "artifact.zip.sig"
    generate_ed25519_keypair(private_key, public_key)
    sign_archive(archive, private_key, signature)
    return allowed, target, archive, manifest, public_key, signature


def test_host_executor_dry_run_changes_nothing(tmp_path):
    allowed, target, _archive, manifest, public_key, signature = _fixture(tmp_path)
    result = execute_host_staging(
        manifest, allowed_site_roots=(allowed,), public_key=public_key, signature=signature,
    )
    assert result["mode"] == "host-dry-run"
    assert result["applied"] is False
    assert not (target / "releases").exists()
    assert not (target / ".bamdeploy").exists()
    assert result["not_executed"] == ["activate_release", "http_health_check"]


def test_host_executor_apply_requires_explicit_approval(tmp_path):
    if os.geteuid() == 0:
        pytest.skip("CI host executor test requires non-root account")
    allowed, _target, _archive, manifest, public_key, signature = _fixture(tmp_path)
    with pytest.raises(HostExecutionError, match="approve-mutations"):
        execute_host_staging(
            manifest, allowed_site_roots=(allowed,), public_key=public_key, signature=signature,
            apply=True,
        )


def test_host_executor_stages_and_verifies_signed_release(tmp_path):
    if os.geteuid() == 0:
        pytest.skip("CI host executor test requires non-root account")
    allowed, target, _archive, manifest, public_key, signature = _fixture(tmp_path)
    result = execute_host_staging(
        manifest, allowed_site_roots=(allowed,), public_key=public_key, signature=signature,
        apply=True, approve_mutations=True, actor="ci-operator",
    )
    assert result["mode"] == "host-staging-applied"
    assert [item["status"] for item in result["results"]] == ["success"] * 3
    assert (target / "releases" / "host-r1" / "index.html").read_text() == "safe staged content"
    assert not (target / "current").exists()
    audit = target / ".bamdeploy" / "audit.jsonl"
    assert audit.stat().st_mode & 0o777 == 0o600
    records = [json.loads(line) for line in audit.read_text().splitlines()]
    assert len(records) == 3
    assert all(record["status"] == "success" for record in records)
    assert all("secret" not in json.dumps(record).lower() for record in records)


def test_host_executor_accepts_root_execution_mode(tmp_path, monkeypatch):
    allowed, _target, _archive, manifest, public_key, signature = _fixture(tmp_path)
    monkeypatch.setattr("bamdeploy.host_executor.os.geteuid", lambda: 0)
    result = execute_host_staging(
        manifest, allowed_site_roots=(allowed,), public_key=public_key, signature=signature,
    )
    assert result["mode"] == "host-dry-run"
    assert result["effective_uid"] == 0


def test_host_executor_refuses_target_outside_allowlist(tmp_path):
    if os.geteuid() == 0:
        pytest.skip("CI host executor test requires non-root account")
    _allowed, _target, _archive, manifest, public_key, signature = _fixture(tmp_path)
    outside = tmp_path / "outside"
    outside.mkdir()
    with pytest.raises(Exception, match="outside"):
        execute_host_staging(
            manifest, allowed_site_roots=(outside,), public_key=public_key, signature=signature,
        )


def test_host_executor_refuses_invalid_signature_before_mutation(tmp_path):
    if os.geteuid() == 0:
        pytest.skip("CI host executor test requires non-root account")
    allowed, target, _archive, manifest, public_key, signature = _fixture(tmp_path)
    signature.write_text("invalid", encoding="utf-8")
    with pytest.raises(HostExecutionError, match="signature"):
        execute_host_staging(
            manifest, allowed_site_roots=(allowed,), public_key=public_key, signature=signature,
            apply=True, approve_mutations=True,
        )
    assert not (target / "releases").exists()


def test_host_executor_refuses_unowned_target(tmp_path, monkeypatch):
    allowed, _target, _archive, manifest, public_key, signature = _fixture(tmp_path)
    if os.geteuid() == 0:
        pytest.skip("CI host executor test requires non-root account")
    real_uid = os.geteuid()
    monkeypatch.setattr("bamdeploy.host_executor.os.geteuid", lambda: real_uid + 1)
    with pytest.raises(HostExecutionError, match="owned"):
        execute_host_staging(
            manifest, allowed_site_roots=(allowed,), public_key=public_key, signature=signature,
        )


def test_host_executor_requires_allowlist(tmp_path):
    if os.geteuid() == 0:
        pytest.skip("CI host executor test requires non-root account")
    _allowed, _target, _archive, manifest, public_key, signature = _fixture(tmp_path)
    with pytest.raises(HostExecutionError, match="allowed site root"):
        execute_host_staging(
            manifest, allowed_site_roots=(), public_key=public_key, signature=signature,
        )



def test_host_executor_preflights_audit_directory_before_site_mutation(tmp_path):
    if os.geteuid() == 0:
        pytest.skip("CI host executor test requires non-root account")
    allowed, target, _archive, manifest, public_key, signature = _fixture(tmp_path)
    outside = tmp_path / "outside-audit"
    outside.mkdir()
    (target / ".bamdeploy").symlink_to(outside, target_is_directory=True)
    with pytest.raises(HostExecutionError, match="Audit directory"):
        execute_host_staging(
            manifest, allowed_site_roots=(allowed,), public_key=public_key, signature=signature,
            apply=True, approve_mutations=True,
        )
    assert not (target / "releases").exists()
    assert not list(outside.iterdir())


@pytest.mark.parametrize(("status", "rolled_back"), [(200, False), (503, True)])
def test_host_executor_health_guarded_activation_and_rollback(tmp_path, status, rolled_back):
    allowed, target, archive, manifest, public_key, signature = _fixture(tmp_path)
    initialize_release_layout(target)
    stage_release_from_zip(target, archive, "host-r0")
    activate_release(target, "host-r0")

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(status)
            self.end_headers()

        def log_message(self, *_args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        result = execute_host_staging(
            manifest, allowed_site_roots=(allowed,), public_key=public_key,
            signature=signature, apply=True, approve_mutations=True,
            activate=True, health_url=f"http://127.0.0.1:{server.server_port}/health",
        )
    finally:
        server.shutdown()
        thread.join(timeout=2)
        server.server_close()

    assert result["results"][-1]["result"]["rolled_back"] is rolled_back
    active = (target / "current").resolve().name
    assert active == ("host-r0" if rolled_back else "host-r1")
    assert result["services_restarted"] is False
