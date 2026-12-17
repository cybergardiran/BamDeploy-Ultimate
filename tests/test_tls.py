from __future__ import annotations

import socket
import ssl
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from bamdeploy.tls import TLSCheckError, check_tls_certificate


class FakeConnection:
    def __init__(self, certificate):
        self.certificate = certificate

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def getpeercert(self):
        return self.certificate

    def cipher(self):
        return ("TLS_AES_256_GCM_SHA384", "TLSv1.3", 256)

    def version(self):
        return "TLSv1.3"


def _certificate(days: int):
    expiry = datetime.now(timezone.utc) + timedelta(days=days)
    return {
        "notAfter": expiry.strftime("%b %d %H:%M:%S %Y GMT"),
        "notBefore": "Jan 01 00:00:00 2026 GMT",
        "subject": ((("commonName", "example.test"),),),
        "issuer": ((("organizationName", "Example CA"),),),
        "subjectAltName": (("DNS", "example.test"), ("DNS", "*.example.test")),
    }


def test_tls_check_reports_valid_trusted_certificate(monkeypatch):
    monkeypatch.setattr("bamdeploy.tls._connect", lambda *args: FakeConnection(_certificate(90)))
    report = check_tls_certificate("example.test")
    assert report["tls_valid"] is True
    assert report["certificate_status"] == "valid"
    assert report["trust_and_hostname_verified"] is True
    assert report["subject_alt_names"][0] == {"type": "DNS", "value": "example.test"}
    assert report["certificate_issued_or_renewed"] is False
    assert report["dns_changed"] is False


def test_tls_check_warns_when_certificate_near_expiry(monkeypatch):
    monkeypatch.setattr("bamdeploy.tls._connect", lambda *args: FakeConnection(_certificate(5)))
    report = check_tls_certificate("example.test", warn_days=14)
    assert report["certificate_status"] == "expiring_soon"
    assert report["days_remaining"] <= 14


def test_tls_check_rejects_invalid_hostname_before_network(monkeypatch):
    called = False

    def unexpected(*args):
        nonlocal called
        called = True
        raise AssertionError("network must not be used")

    monkeypatch.setattr("bamdeploy.tls._connect", unexpected)
    with pytest.raises(TLSCheckError, match="invalid characters"):
        check_tls_certificate("https://example.test/path")
    assert called is False


@pytest.mark.parametrize("port", [0, -1, 65536, True, "443"])
def test_tls_check_rejects_invalid_port(monkeypatch, port):
    monkeypatch.setattr("bamdeploy.tls._connect", lambda *args: FakeConnection(_certificate(90)))
    with pytest.raises(TLSCheckError, match="Port must"):
        check_tls_certificate("example.test", port=port)


def test_tls_check_reports_trust_or_hostname_failure(monkeypatch):
    def fail(*args):
        raise ssl.SSLCertVerificationError("certificate verify failed")

    monkeypatch.setattr("bamdeploy.tls._connect", fail)
    with pytest.raises(TLSCheckError, match="TLS connection or certificate validation failed"):
        check_tls_certificate("example.test")
