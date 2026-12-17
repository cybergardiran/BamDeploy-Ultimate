from __future__ import annotations

import shutil
import subprocess

import pytest

from bamdeploy.webserver import render_nginx_site


@pytest.mark.parametrize(
    ("mode", "options"),
    [
        ("static", {}),
        ("proxy", {"upstream_port": 3000}),
    ],
)
def test_rendered_nginx_config_passes_real_nginx_parser(tmp_path, mode, options):
    nginx = shutil.which("nginx")
    if nginx is None:
        pytest.skip("nginx binary is not installed")
    rendered = render_nginx_site(
        "example.test",
        "/var/www/example.test/current/public",
        mode=mode,
        **options,
    )["config"].replace("listen 80;", "listen 127.0.0.1:18080;")
    config = tmp_path / "nginx.conf"
    config.write_text(
        "worker_processes 1;\n"
        f"error_log {tmp_path / 'error.log'};\n"
        f"pid {tmp_path / 'nginx.pid'};\n"
        "events { worker_connections 64; }\n"
        f"http {{ access_log off;\n{rendered}\n}}\n",
        encoding="utf-8",
    )
    result = subprocess.run(
        [nginx, "-t", "-q", "-c", str(config), "-p", str(tmp_path)],
        capture_output=True,
        text=True,
        check=False,
        timeout=10,
    )
    assert result.returncode == 0, result.stderr
