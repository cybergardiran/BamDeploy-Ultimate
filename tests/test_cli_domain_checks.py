from __future__ import annotations

import sys

from bamdeploy import cli


def test_dns_check_cli_reports_resolved_addresses(tmp_path, monkeypatch, capsys):
    captured = {}

    def fake_check(hostname, *, expected_addresses=()):
        captured["hostname"] = hostname
        captured["expected"] = expected_addresses
        return {
            "hostname": hostname,
            "addresses": ["192.0.2.10"],
            "ipv4": ["192.0.2.10"],
            "ipv6": [],
            "expected_addresses": list(expected_addresses),
            "matching_addresses": ["192.0.2.10"],
            "status": "match",
            "read_only": True,
        }

    monkeypatch.setattr(cli, "check_dns_records", fake_check)
    monkeypatch.setattr(sys, "argv", [
        "bamdeploy", "dns-check", "example.test",
        "--expected-address", "192.0.2.10",
    ])

    assert cli.main() == 0
    assert captured == {"hostname": "example.test", "expected": ("192.0.2.10",)}
    assert '"status": "match"' in capsys.readouterr().out


def test_dns_check_cli_returns_nonzero_for_address_mismatch(monkeypatch, capsys):
    monkeypatch.setattr(cli, "check_dns_records", lambda *args, **kwargs: {
        "hostname": "example.test", "status": "mismatch",
        "addresses": ["192.0.2.10"], "expected_addresses": ["192.0.2.11"],
    })
    monkeypatch.setattr(sys, "argv", ["bamdeploy", "dns-check", "example.test", "--expected-address", "192.0.2.11"])

    assert cli.main() == 1
    assert '"status": "mismatch"' in capsys.readouterr().out


def test_dns_check_cli_reports_validation_error(monkeypatch, capsys):
    monkeypatch.setattr(cli, "check_dns_records", lambda *args, **kwargs: (_ for _ in ()).throw(cli.DNSCheckError("bad hostname")))
    monkeypatch.setattr(sys, "argv", ["bamdeploy", "dns-check", "bad host"])

    assert cli.main() == 2
    assert "ERROR: bad hostname" in capsys.readouterr().err


def test_tls_check_cli_reports_valid_certificate(monkeypatch, capsys):
    captured = {}

    def fake_check(hostname, *, port=443, timeout=5.0, warn_days=30):
        captured.update(hostname=hostname, port=port, timeout=timeout, warn_days=warn_days)
        return {"hostname": hostname, "certificate_status": "valid", "tls_valid": True}

    monkeypatch.setattr(cli, "check_tls_certificate", fake_check)
    monkeypatch.setattr(sys, "argv", [
        "bamdeploy", "tls-check", "example.test",
        "--port", "8443", "--timeout", "3", "--warn-days", "14",
    ])

    assert cli.main() == 0
    assert captured == {"hostname": "example.test", "port": 8443, "timeout": 3.0, "warn_days": 14}
    assert '"certificate_status": "valid"' in capsys.readouterr().out


def test_tls_check_cli_returns_warning_for_expiring_certificate(monkeypatch, capsys):
    monkeypatch.setattr(cli, "check_tls_certificate", lambda *args, **kwargs: {
        "hostname": "example.test", "certificate_status": "expiring_soon", "days_remaining": 4,
    })
    monkeypatch.setattr(sys, "argv", ["bamdeploy", "tls-check", "example.test"])

    assert cli.main() == 1
    assert '"certificate_status": "expiring_soon"' in capsys.readouterr().out


def test_tls_check_cli_reports_connection_error(monkeypatch, capsys):
    monkeypatch.setattr(cli, "check_tls_certificate", lambda *args, **kwargs: (_ for _ in ()).throw(cli.TLSCheckError("certificate validation failed")))
    monkeypatch.setattr(sys, "argv", ["bamdeploy", "tls-check", "example.test"])

    assert cli.main() == 2
    assert "ERROR: certificate validation failed" in capsys.readouterr().err
