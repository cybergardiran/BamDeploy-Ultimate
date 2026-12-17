"""Read-only DNS resolution and optional deployment-address preflight."""
from __future__ import annotations

import ipaddress
import socket
from typing import Any

from bamdeploy.tls import TLSCheckError, _validate_hostname


class DNSCheckError(ValueError):
    """Raised when DNS preflight input or lookup is invalid."""


def check_dns_records(
    hostname: str,
    *,
    expected_addresses: tuple[str, ...] = (),
) -> dict[str, Any]:
    """Resolve A/AAAA records through the host resolver and optionally compare expected IPs."""
    try:
        host = _validate_hostname(hostname)
    except TLSCheckError as exc:
        raise DNSCheckError(str(exc)) from exc

    expected: set[str] = set()
    for address in expected_addresses:
        try:
            expected.add(str(ipaddress.ip_address(address)))
        except ValueError as exc:
            raise DNSCheckError(f"Invalid expected IP address: {address!r}.") from exc

    try:
        records = socket.getaddrinfo(host, None, family=socket.AF_UNSPEC, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise DNSCheckError(f"DNS resolution failed for {host} ({exc.__class__.__name__}).") from exc
    except OSError as exc:
        raise DNSCheckError(f"DNS resolver failed for {host} ({exc.__class__.__name__}).") from exc

    addresses = sorted({
        str(ipaddress.ip_address(record[4][0].split("%", 1)[0]))
        for record in records
    })
    if not addresses:
        raise DNSCheckError(f"No A or AAAA addresses were returned for {host}.")

    if expected:
        matches = sorted(set(addresses) & expected)
        status = "match" if set(addresses) == expected else "mismatch"
    else:
        matches = []
        status = "resolved"

    return {
        "hostname": host,
        "addresses": addresses,
        "ipv4": [address for address in addresses if ipaddress.ip_address(address).version == 4],
        "ipv6": [address for address in addresses if ipaddress.ip_address(address).version == 6],
        "expected_addresses": sorted(expected),
        "matching_addresses": matches,
        "status": status,
        "resolver": "system",
        "read_only": True,
        "dns_records_changed": False,
        "ttl_available": False,
    }
