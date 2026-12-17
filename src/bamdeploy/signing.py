"""Detached Ed25519 signatures for release archives.

The public key is the trust anchor and must be distributed out-of-band.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import stat
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey


class SignatureError(ValueError):
    """Raised when signing material or a detached signature is invalid."""


def _regular_file(path: str | Path, *, private: bool = False) -> Path:
    item = Path(path).expanduser()
    if item.is_symlink() or not item.is_file():
        raise SignatureError("Key, archive or signature must be a regular non-symlink file.")
    info = item.stat()
    if private and stat.S_IMODE(info.st_mode) & 0o077:
        raise SignatureError("Private key permissions are too broad; use mode 0600.")
    return item


def _archive_digest(path: str | Path) -> tuple[Path, str, int]:
    item = _regular_file(path)
    digest = hashlib.sha256()
    size = 0
    with item.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            size += len(chunk)
            digest.update(chunk)
    return item, digest.hexdigest(), size


def generate_ed25519_keypair(private_path: str | Path, public_path: str | Path) -> dict:
    private_target = Path(private_path).expanduser()
    public_target = Path(public_path).expanduser()
    if private_target == public_target or private_target.exists() or private_target.is_symlink():
        raise SignatureError("Private key destination already exists or conflicts.")
    if public_target.exists() or public_target.is_symlink():
        raise SignatureError("Public key destination already exists.")
    if not private_target.parent.is_dir() or not public_target.parent.is_dir():
        raise SignatureError("Key parent directories must already exist.")
    key = Ed25519PrivateKey.generate()
    private_bytes = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    public_bytes = key.public_key().public_bytes(
        serialization.Encoding.PEM,
        serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    private_fd = os.open(private_target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        os.write(private_fd, private_bytes)
        os.fsync(private_fd)
    finally:
        os.close(private_fd)
    try:
        public_fd = os.open(public_target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
        try:
            os.write(public_fd, public_bytes)
            os.fsync(public_fd)
        finally:
            os.close(public_fd)
    except BaseException:
        private_target.unlink(missing_ok=True)
        raise
    return {"algorithm": "Ed25519", "private_key": str(private_target), "public_key": str(public_target),
            "private_key_mode": "0600", "public_key_mode": "0644"}


def sign_archive(archive: str | Path, private_key_path: str | Path, signature_path: str | Path) -> dict:
    archive_path, digest, size = _archive_digest(archive)
    key_path = _regular_file(private_key_path, private=True)
    target = Path(signature_path).expanduser()
    if target.exists() or target.is_symlink() or not target.parent.is_dir():
        raise SignatureError("Signature destination must be new and its parent must exist.")
    try:
        key = serialization.load_pem_private_key(key_path.read_bytes(), password=None)
    except (ValueError, TypeError) as exc:
        raise SignatureError("Private key is not a valid unencrypted PEM key.") from exc
    if not isinstance(key, Ed25519PrivateKey):
        raise SignatureError("Private key must use Ed25519.")
    payload = {"schema": 1, "algorithm": "Ed25519", "artifact": archive_path.name,
               "size": size, "sha256": digest}
    message = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    envelope = payload | {"signature": base64.b64encode(key.sign(message)).decode("ascii")}
    fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
    try:
        os.write(fd, (json.dumps(envelope, sort_keys=True, indent=2) + "\n").encode())
        os.fsync(fd)
    finally:
        os.close(fd)
    return {"signature": str(target), "artifact": archive_path.name, "sha256": digest, "algorithm": "Ed25519"}


def verify_archive_signature(archive: str | Path, public_key_path: str | Path, signature_path: str | Path) -> dict:
    archive_path, digest, size = _archive_digest(archive)
    key_path = _regular_file(public_key_path)
    sig_path = _regular_file(signature_path)
    try:
        key = serialization.load_pem_public_key(key_path.read_bytes())
        envelope = json.loads(sig_path.read_text(encoding="utf-8"))
    except (ValueError, TypeError, OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise SignatureError("Public key or signature envelope is invalid.") from exc
    if not isinstance(key, Ed25519PublicKey):
        raise SignatureError("Public key must use Ed25519.")
    if not isinstance(envelope, dict) or set(envelope) != {"schema", "algorithm", "artifact", "size", "sha256", "signature"}:
        raise SignatureError("Signature envelope schema is invalid.")
    payload = {name: envelope[name] for name in ("schema", "algorithm", "artifact", "size", "sha256")}
    if payload != {"schema": 1, "algorithm": "Ed25519", "artifact": archive_path.name,
                   "size": size, "sha256": digest}:
        raise SignatureError("Artifact metadata or SHA-256 does not match the signed envelope.")
    try:
        signature = base64.b64decode(envelope["signature"], validate=True)
        message = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
        key.verify(signature, message)
    except (ValueError, TypeError, InvalidSignature) as exc:
        raise SignatureError("Detached signature is malformed or invalid.") from exc
    return {"valid": True, "algorithm": "Ed25519", "artifact": archive_path.name,
            "size": size, "sha256": digest}
