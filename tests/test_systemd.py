from __future__ import annotations

import pytest

from bamdeploy.systemd import SystemdUnitError, render_systemd_unit


def test_renders_hardened_non_root_service_unit():
    result = render_systemd_unit(
        "catalog-api.service",
        user="catalog",
        group="catalog",
        working_directory="/var/www/catalog/current",
        executable="/usr/bin/node",
        arguments=["server.js", "--port=3100"],
        read_write_paths=["/var/www/catalog/current/storage"],
        environment_file="/etc/bamdeploy/env/catalog/app.env",
    )
    config = result["config"]
    assert result["applied"] is False
    assert "User=catalog" in config
    assert "NoNewPrivileges=true" in config
    assert "ProtectSystem=strict" in config
    assert "ReadWritePaths=/var/www/catalog/current/storage" in config
    assert "EnvironmentFile=/etc/bamdeploy/env/catalog/app.env" in config


@pytest.mark.parametrize(
    "kwargs",
    [
        {"user": "root", "group": "catalog"},
        {"user": "catalog", "group": "root"},
        {"user": "catalog", "group": "catalog", "arguments": ["--flag=value\nExecStart=/bin/sh"]},
        {"user": "catalog", "group": "catalog", "read_write_paths": ["/etc"]},
        {"user": "catalog", "group": "catalog", "read_write_paths": ["/var/www/other/shared"]},
        {"user": "catalog", "group": "catalog", "environment_file": "/etc/bamdeploy/env/other/app.env"},
    ],
)
def test_rejects_unsafe_service_inputs(kwargs):
    defaults = {
        "unit_name": "catalog.service",
        "working_directory": "/var/www/catalog/current",
        "executable": "/usr/bin/node",
    }
    defaults.update(kwargs)
    with pytest.raises(SystemdUnitError):
        render_systemd_unit(**defaults)
