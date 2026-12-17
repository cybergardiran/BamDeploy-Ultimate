from __future__ import annotations

import os

import pytest

from bamdeploy.signing import (
    SignatureError,
    generate_ed25519_keypair,
    sign_archive,
    verify_archive_signature,
)


def test_ed25519_sign_and_verify_archive(tmp_path):
    private = tmp_path / "private.pem"
    public = tmp_path / "public.pem"
    archive = tmp_path / "release.zip"
    signature = tmp_path / "release.zip.sig"
    archive.write_bytes(b"release artifact")

    generated = generate_ed25519_keypair(private, public)
    assert generated["private_key_mode"] == "0600"
    assert os.stat(private).st_mode & 0o777 == 0o600
    sign_archive(archive, private, signature)
    assert verify_archive_signature(archive, public, signature)["valid"] is True


def test_tampered_archive_fails_verification(tmp_path):
    private, public = tmp_path / "private.pem", tmp_path / "public.pem"
    archive, signature = tmp_path / "release.zip", tmp_path / "release.sig"
    archive.write_bytes(b"original")
    generate_ed25519_keypair(private, public)
    sign_archive(archive, private, signature)
    archive.write_bytes(b"tampered")

    with pytest.raises(SignatureError, match="does not match"):
        verify_archive_signature(archive, public, signature)


def test_wrong_public_key_fails_verification(tmp_path):
    private1, public1 = tmp_path / "a.key", tmp_path / "a.pub"
    private2, public2 = tmp_path / "b.key", tmp_path / "b.pub"
    archive, signature = tmp_path / "a.zip", tmp_path / "a.sig"
    archive.write_bytes(b"artifact")
    generate_ed25519_keypair(private1, public1)
    generate_ed25519_keypair(private2, public2)
    sign_archive(archive, private1, signature)

    with pytest.raises(SignatureError, match="invalid"):
        verify_archive_signature(archive, public2, signature)


def test_private_key_with_broad_permissions_is_rejected(tmp_path):
    private, public = tmp_path / "private.pem", tmp_path / "public.pem"
    archive, signature = tmp_path / "a.zip", tmp_path / "a.sig"
    archive.write_bytes(b"artifact")
    generate_ed25519_keypair(private, public)
    private.chmod(0o644)

    with pytest.raises(SignatureError, match="permissions"):
        sign_archive(archive, private, signature)


def test_key_generation_never_overwrites_existing_key(tmp_path):
    private, public = tmp_path / "private.pem", tmp_path / "public.pem"
    private.write_text("keep", encoding="utf-8")

    with pytest.raises(SignatureError, match="already exists"):
        generate_ed25519_keypair(private, public)

    assert private.read_text(encoding="utf-8") == "keep"
