from __future__ import annotations

import pytest

from bamdeploy.webserver import WebServerConfigError, render_nginx_site


def test_render_static_site_is_review_only():
    result = render_nginx_site("shop.example.com", "/var/www/shop.example.com/current/public")

    assert result["mode"] == "nginx-render-only"
    assert result["applied"] is False
    assert "try_files $uri $uri/ =404;" in result["config"]
    assert "server_name shop.example.com;" in result["config"]


def test_render_loopback_proxy():
    result = render_nginx_site(
        "app.example.com", "/var/www/app.example.com/current/public",
        mode="proxy", upstream_port=3000,
    )

    assert "proxy_pass http://127.0.0.1:3000;" in result["config"]
    assert "X-Forwarded-Proto $scheme" in result["config"]


def test_render_php_fpm_site():
    result = render_nginx_site(
        "cms.example.com", "/var/www/cms.example.com/current/public",
        mode="php-fpm", php_socket="/run/php/php8.3-fpm.sock",
    )

    assert "fastcgi_pass unix:/run/php/php8.3-fpm.sock;" in result["config"]
    assert "try_files $uri =404;" in result["config"]


def test_tls_paths_are_domain_scoped():
    result = render_nginx_site(
        "shop.example.com", "/var/www/shop.example.com/current/public",
        certificate="/etc/letsencrypt/live/shop.example.com/fullchain.pem",
        private_key="/etc/letsencrypt/live/shop.example.com/privkey.pem",
    )

    assert result["tls_enabled"] is True
    assert "listen 443 ssl;" in result["config"]


@pytest.mark.parametrize("domain", ["bad; include /tmp/x", "localhost", "-bad.example.com", "x..example.com"])
def test_reject_unsafe_domain(domain):
    with pytest.raises(WebServerConfigError):
        render_nginx_site(domain, "/var/www/site/current/public")


@pytest.mark.parametrize("root", ["/etc/nginx", "/var/www/../etc", "/var/www/site;include", "relative/path"])
def test_reject_unsafe_document_root(root):
    with pytest.raises(WebServerConfigError):
        render_nginx_site("site.example.com", root)


@pytest.mark.parametrize("host", ["0.0.0.0", "192.0.2.1", "example.com"])
def test_proxy_rejects_non_loopback_upstream(host):
    with pytest.raises(WebServerConfigError):
        render_nginx_site(
            "app.example.com", "/var/www/app/current/public",
            mode="proxy", upstream_host=host, upstream_port=3000,
        )


def test_proxy_rejects_low_or_missing_port():
    for port in (None, 80, 443, 65536):
        with pytest.raises(WebServerConfigError):
            render_nginx_site(
                "app.example.com", "/var/www/app/current/public",
                mode="proxy", upstream_port=port,
            )


def test_php_rejects_untrusted_socket_path():
    with pytest.raises(WebServerConfigError):
        render_nginx_site(
            "cms.example.com", "/var/www/cms/current/public",
            mode="php-fpm", php_socket="/tmp/attacker.sock",
        )


def test_reject_tls_path_for_other_domain():
    with pytest.raises(WebServerConfigError):
        render_nginx_site(
            "shop.example.com", "/var/www/shop/current/public",
            certificate="/etc/letsencrypt/live/other.example.com/fullchain.pem",
            private_key="/etc/letsencrypt/live/other.example.com/privkey.pem",
        )
