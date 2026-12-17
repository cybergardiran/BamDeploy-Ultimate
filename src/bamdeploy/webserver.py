"""Render-only Nginx virtual-host configuration plans.

This module never writes configuration files, runs nginx, or reloads services.
"""
from __future__ import annotations

import ipaddress
import re
from pathlib import PurePosixPath


class WebServerConfigError(ValueError):
    """Raised when an Nginx configuration input is unsafe or unsupported."""


_DOMAIN_LABEL = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")
_SAFE_PATH = re.compile(r"^/[A-Za-z0-9_./-]+$")
_PHP_SOCKET = re.compile(r"^/run/php/[A-Za-z0-9_.-]+\.sock$")
_TLS_PATH = re.compile(r"^/etc/letsencrypt/live/[A-Za-z0-9.-]+/(?:fullchain|privkey)\.pem$")


def _domain(value: str) -> str:
    if not isinstance(value, str) or len(value) > 253:
        raise WebServerConfigError("A valid DNS hostname is required.")
    value = value.rstrip(".").lower()
    labels = value.split(".")
    if len(labels) < 2 or any(not _DOMAIN_LABEL.fullmatch(label) for label in labels):
        raise WebServerConfigError("Domain must be a valid multi-label DNS hostname.")
    return value


def _document_root(value: str) -> str:
    if not isinstance(value, str) or not _SAFE_PATH.fullmatch(value):
        raise WebServerConfigError("Document root must be a simple absolute path.")
    path = PurePosixPath(value)
    if ".." in path.parts or path.as_posix() != value.rstrip("/") or not value.startswith("/var/www/"):
        raise WebServerConfigError("Document root must be canonical and located under /var/www/.")
    if len(path.parts) < 4:
        raise WebServerConfigError("Document root must identify a site directory under /var/www/.")
    return value.rstrip("/")


def _tls(domain: str, certificate: str | None, private_key: str | None) -> tuple[str, str] | None:
    if (certificate is None) != (private_key is None):
        raise WebServerConfigError("Both TLS certificate and private key paths are required.")
    if certificate is None:
        return None
    if not _TLS_PATH.fullmatch(certificate) or not _TLS_PATH.fullmatch(private_key or ""):
        raise WebServerConfigError("TLS files must be standard files under /etc/letsencrypt/live/.")
    expected = f"/etc/letsencrypt/live/{domain}/"
    if not certificate.startswith(expected) or not private_key.startswith(expected):
        raise WebServerConfigError("TLS certificate paths must match the configured domain.")
    if not certificate.endswith("/fullchain.pem") or not private_key.endswith("/privkey.pem"):
        raise WebServerConfigError("Use fullchain.pem and privkey.pem for TLS.")
    return certificate, private_key


def render_nginx_site(
    domain: str,
    document_root: str,
    *,
    mode: str = "static",
    upstream_host: str = "127.0.0.1",
    upstream_port: int | None = None,
    php_socket: str | None = None,
    certificate: str | None = None,
    private_key: str | None = None,
) -> dict:
    """Return a reviewable Nginx server block; no host state is changed."""
    hostname = _domain(domain)
    root = _document_root(document_root)
    tls = _tls(hostname, certificate, private_key)

    lines = [
        "server {",
        "    listen 80;",
        f"    server_name {hostname};",
    ]
    if tls:
        lines.extend([
            "    listen 443 ssl;",
            f"    ssl_certificate {tls[0]};",
            f"    ssl_certificate_key {tls[1]};",
            "    ssl_protocols TLSv1.2 TLSv1.3;",
        ])

    if mode == "static":
        lines.extend([
            f"    root {root};",
            "    index index.html;",
            "    location / {",
            "        try_files $uri $uri/ =404;",
            "    }",
        ])
    elif mode == "proxy":
        try:
            address = ipaddress.ip_address(upstream_host)
        except ValueError as exc:
            raise WebServerConfigError("Proxy upstream must be a loopback IP address.") from exc
        if not address.is_loopback or upstream_port is None or isinstance(upstream_port, bool) or not 1024 <= upstream_port <= 65535:
            raise WebServerConfigError("Proxy upstream must use a loopback IP and port 1024-65535.")
        authority = f"[{address}]" if address.version == 6 else str(address)
        lines.extend([
            "    location / {",
            f"        proxy_pass http://{authority}:{upstream_port};",
            "        proxy_http_version 1.1;",
            "        proxy_set_header Host $host;",
            "        proxy_set_header X-Real-IP $remote_addr;",
            "        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;",
            "        proxy_set_header X-Forwarded-Proto $scheme;",
            "    }",
        ])
    elif mode == "php-fpm":
        if not isinstance(php_socket, str) or not _PHP_SOCKET.fullmatch(php_socket):
            raise WebServerConfigError("PHP-FPM must use a socket under /run/php/ with a .sock suffix.")
        lines.extend([
            f"    root {root};",
            "    index index.php index.html;",
            "    location / {",
            "        try_files $uri $uri/ /index.php?$query_string;",
            "    }",
            "    location ~ \\.php$ {",
            "        try_files $uri =404;",
            "        include snippets/fastcgi-php.conf;",
            f"        fastcgi_pass unix:{php_socket};",
            "    }",
        ])
    else:
        raise WebServerConfigError("Mode must be one of: static, proxy, php-fpm.")

    lines.extend([
        "    location ~ /\\.(?!well-known).* {",
        "        deny all;",
        "    }",
        "}",
        "",
    ])
    config = "\n".join(lines)
    return {
        "mode": "nginx-render-only",
        "domain": hostname,
        "deployment_mode": mode,
        "tls_enabled": tls is not None,
        "config": config,
        "applied": False,
        "warnings": [
            "Review paths, ownership, PHP-FPM socket and upstream before use.",
            "Run nginx -t in a controlled environment before installation or reload.",
            "This command does not write files, enable sites, change firewall rules or reload Nginx.",
        ],
    }
