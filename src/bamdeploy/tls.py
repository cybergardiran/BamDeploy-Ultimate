"""Read-only TLS certificate inspection for a remote HTTPS endpoint."""
from __future__ import annotations

import re
import socket
import ssl
from datetime import datetime, timezone
from typing import Any

_HOST_LABEL = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?$")


class TLSCheckError(ValueError):
    """Raised when TLS inspection input or connection is invalid."""


def _validate_hostname(hostname: str) -> str:
    if not isinstance(hostname, str) or not hostname or hostname != hostname.strip():
        raise TLSCheckError("A valid hostname or IP address is required.")
    if any(char in hostname for char in "/\\\\@?#[]") or len(hostname) > 253:
        raise TLSCheckError("Hostname contains invalid characters.")
    try:
        ascii_host = hostname.encode("idna").decode("ascii")
    except UnicodeError as exc:
        raise TLSCheckError("Hostname is not valid IDNA.") from exc
    if not ascii_host:
        raise TLSCheckError("A valid hostname or IP address is required.")
    try:
        import ipaddress
        ipaddress.ip_address(ascii_host)
        return ascii_host
    except ValueError:
        pass
    labels = ascii_host.rstrip(".").split(".")
    if not labels or any(not _HOST_LABEL.fullmatch(label) for label in labels):
        raise TLSCheckError("Hostname must contain valid DNS labels.")
    return ascii_host


def _connect(hostname: str, port: int, timeout: float):
    raw = socket.create_connection((hostname, port), timeout=timeout)
    context = ssl.create_default_context()
    return context.wrap_socket(raw, server_hostname=hostname)


def check_tls_certificate(
    hostname: str,
    *,
    port: int = 443,
    timeout: float = 5.0,
    warn_days: int = 30,
) -> dict[str, Any]:
    """Inspect a trusted, hostname-valid TLS certificate without changing remote state."""
    host = _validate_hostname(hostname)
    if isinstance(port, bool) or not isinstance(port, int) or not 1 <= port <= 65535:
        raise TLSCheckError("Port must be an integer between 1 and 65535.")
    if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or not 0.2 <= timeout <= 30:
        raise TLSCheckError("Timeout must be between 0.2 and 30 seconds.")
    if isinstance(warn_days, bool) or not isinstance(warn_days, int) or not 1 <= warn_days <= 365:
        raise TLSCheckError("Warning window must be between 1 and 365 days.")

    try:
        with _connect(host, port, float(timeout)) as connection:
            certificate = connection.getpeercert()
            cipher = connection.cipher()
            tls_version = connection.version()
    except (OSError, ssl.SSLError, TimeoutError) as exc:
        raise TLSCheckError(
            f"TLS connection or certificate validation failed for {host}:{port} ({type(exc).__name__})."
        ) from exc

    not_after = certificate.get("notAfter")
    if not not_after:
        raise TLSCheckError("Peer did not provide a readable certificate expiry.")
    try:
        expiry = datetime.fromtimestamp(ssl.cert_time_to_seconds(not_after), tz=timezone.utc)
    except (ValueError, OverflowError) as exc:
        raise TLSCheckError("Certificate expiry date could not be parsed.") from exc

    now = datetime.now(timezone.utc)
    days_remaining = (expiry - now).total_seconds() / 86400
    subject = {
        key: value
        for group in certificate.get("subject", ())
        for key, value in group
    }
    issuer = {
        key: value
        for group in certificate.get("issuer", ())
        for key, value in group
    }
    san = [
        {"type": kind, "value": value}
        for kind, value in certificate.get("subjectAltName", ())
    ]
    status = "expired" if days_remaining < 0 else (
        "expiring_soon" if days_remaining <= warn_days else "valid"
    )
    return {
        "hostname": host,
        "port": port,
        "tls_valid": True,
        "certificate_status": status,
        "subject": subject,
        "issuer": issuer,
        "subject_alt_names": san,
        "not_before": certificate.get("notBefore"),
        "not_after": not_after,
        "expires_at_utc": expiry.isoformat(),
        "days_remaining": round(days_remaining, 2),
        "warning_window_days": warn_days,
        "tls_version": tls_version,
        "cipher": cipher[0] if cipher else None,
        "trust_and_hostname_verified": True,
        "read_only": True,
        "certificate_issued_or_renewed": False,
        "dns_changed": False,
    }
