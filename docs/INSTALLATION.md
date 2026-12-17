# Installation and first checks

BamDeploy Ultimate currently provides inspection, planning and controlled release primitives. It is **not yet a turnkey production installer or complete server orchestrator**.

## Supported development/test baseline

- Ubuntu 22.04 and 24.04 are the initial CI operating-system targets.
- Python 3.11, 3.12 and 3.13 are tested in GitHub Actions.
- A successful CI run is not a substitute for testing on your own VPS, filesystem, web-server configuration or application.

## Install in an isolated virtual environment

```bash
sudo apt-get update
sudo apt-get install -y python3 python3-venv python3-pip git

git clone https://github.com/cybergardiran/BamDeploy-Ultimate.git
cd BamDeploy-Ultimate

python3 -m venv .venv
. .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install .
```

For development and tests:

```bash
python -m pip install -e ".[dev]"
pytest
ruff check .
```

## Read-only host report

```bash
bamdeploy doctor
```

This reports host OS/Python metadata and presence/version of selected service-manager and web-server binaries. It does not verify configuration syntax, virtual-host routing, PHP-FPM pool health, service status or TLS.

## Important deployment warning

Do not run release commands against a live site until the target layout, ownership, permissions, shared paths, backup/restore process and health endpoint have been reviewed. The `nginx-config` command can render a review-only static, reverse-proxy or PHP-FPM server block; it does not install or validate the config, write to `/etc/nginx`, or reload Nginx. The current tool does not configure Apache, restart systemd services, migrate databases, provision DNS/TLS or integrate DirectAdmin. Preserve databases and uploads; never treat an application update as permission to recreate a database.

## Uninstall

Remove the isolated checkout and virtual environment only after confirming that no site or operator workflow depends on them. The package does not install a system service or write to system directories.
