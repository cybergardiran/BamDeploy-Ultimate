from __future__ import annotations

import socket

import pytest

from bamdeploy.dns import DNSCheckError, check_dns_records


def _record(address: str):
    family = socket.AF_INET6 if ":" in address else socket.AF_INET
    return (family, socket.SOCK_STREAM, 6, "", (address, 0, 0, 0) if family == socket.AF_INET6 else (address, 0))


def test_dns_check_reports_ipv4_and_ipv6(monkeypatch):
    monkeypatch.setattr(
        "bamdeploy.dns.socket.getaddrinfo",
        lambda *args, **kwargs: [_record("192.0.2.10"), _record("2001:db8::10")],
    )
    report = check_dns_records("example.test")
    assert report["status"] == "resolved"
    assert report["ipv4"] == ["192.0.2.10"]
    assert report["ipv6"] == ["2001:db8::10"]
    assert report["dns_records_changed"] is False


def test_dns_check_compares_expected_addresses(monkeypatch):
    monkeypatch.setattr(
        "bamdeploy.dns.socket.getaddrinfo",
        lambda *args, **kwargs: [_record("192.0.2.10")],
    )
    match = check_dns_records("example.test", expected_addresses=("192.0.2.10",))
    mismatch = check_dns_records("example.test", expected_addresses=("192.0.2.11",))
    assert match["status"] == "match"
    assert mismatch["status"] == "mismatch"


def test_dns_check_rejects_invalid_expected_ip_before_lookup(monkeypatch):
    called = False

    def unexpected(*args, **kwargs):
        nonlocal called
        called = True
        raise AssertionError("resolver must not be used")

    monkeypatch.setattr("bamdeploy.dns.socket.getaddrinfo", unexpected)
    with pytest.raises(DNSCheckError, match="Invalid expected IP"):
        check_dns_records("example.test", expected_addresses=("not-an-ip",))
    assert called is False


def test_dns_check_reports_resolution_failure(monkeypatch):
    def fail(*args, **kwargs):
        raise socket.gaierror("not found")

    monkeypatch.setattr("bamdeploy.dns.socket.getaddrinfo", fail)
    with pytest.raises(DNSCheckError, match="DNS resolution failed"):
        check_dns_records("example.test")
