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

## One-command local installer/updater

From a trusted, already-cloned checkout, run:

```bash
bash scripts/install.sh
```

The script creates or upgrades an isolated virtual environment under
`~/.local/share/bamdeploy-ultimate/venv` and links the CLI into
`~/.local/bin/bamdeploy`. It requires Python 3.11+ and does not use sudo,
install OS packages, alter system services, write web-server configuration,
touch site data, or access databases. It updates from the checkout you run it
from; fetch/review Git changes separately before running it.

Optional paths:

```bash
bash scripts/install.sh --prefix "$HOME/.local/share/bamdeploy-ultimate" --bin-dir "$HOME/.local/bin" --python python3
```

If `~/.local/bin` is not in PATH, add it to your shell configuration or invoke
the command by its full path. The installer refuses to replace an existing regular file or unrelated symlink
at the CLI link unless `--force-link` is explicitly supplied. This conflict check
runs before it creates or upgrades the virtual environment.

## Read-only host report

```bash
bamdeploy doctor
```

This reports host OS/Python metadata and presence/version of selected service-manager and web-server binaries. It does not verify configuration syntax, virtual-host routing, PHP-FPM pool health, service status or TLS.

## Ubuntu host preflight

Run `bamdeploy host-preflight` to report the local distribution/version, whether it matches the Ubuntu 22.04/24.04 CI baseline, apt/dpkg availability, root-filesystem capacity and detected memory. It is read-only: it does not refresh apt metadata, install packages, contact the network, or change services. A supported-baseline result is not a production-readiness guarantee.

## Review-only framework build plan

Run `bamdeploy build-plan /path/to/project` to inspect known project manifests and suggest dependency/build steps for Node.js, Composer/PHP and Python projects. The command does not execute package managers, build scripts, containers or network operations. Review all suggested commands against the application documentation and deployment environment before running them. Docker files are detected but container orchestration is not generated.

## One-shot service monitoring

Use `bamdeploy monitor --unit catalog.service --health-url https://catalog.example.com/health` to inspect one explicit systemd service and optionally an HTTP health endpoint. The command is read-only and returns a non-zero status when either check is unhealthy. It is a one-shot probe only: it does not schedule checks, retain history, send alerts, or restart services.

## Constrained host staging (experimental)

The host-stage command is a limited staging milestone, not a turnkey deployer. Run it only as a dedicated unprivileged deployment account. It refuses root, requires an existing target directory owned by that account, checks the target against an explicit site-root allowlist and requires an Ed25519 signature whose public key was trusted out-of-band.

The first invocation is a dry-run:

```bash
bamdeploy host-stage ./manifest.json \
  --allowed-site-root /var/www/sites \
  --public-key /etc/bamdeploy/trusted-release.pub \
  --signature ./site.zip.sig
```

Only after reviewing the plan, archive, target ownership and backup status may an operator explicitly approve inactive staging:

```bash
bamdeploy host-stage ./manifest.json \
  --allowed-site-root /var/www/sites \
  --public-key /etc/bamdeploy/trusted-release.pub \
  --signature ./site.zip.sig \
  --apply --approve-mutations
```

This command initializes the release layout, stages an inactive release and verifies its SHA-256 manifest. It does not activate the release, configure Nginx/systemd, restart services, run build scripts or access a database. Do not use it as a production deployment workflow yet.

## Important deployment warning

Do not run release commands against a live site until the target layout, ownership, permissions, shared paths, backup/restore process and health endpoint have been reviewed. The `nginx-config` command can render a review-only static, reverse-proxy or PHP-FPM server block; it does not install or validate the config, write to `/etc/nginx`, or reload Nginx. The tool has guarded Nginx and systemd adapters, including `release-systemd-activate` for a verified release switch with HTTP readiness and rollback. These commands are dry-run by default and require explicit root approval to apply. They have CI/mock coverage but are not yet validated on a real disposable VPS. Apache management, DNS/TLS provisioning and renewal, DirectAdmin integration, full multi-site orchestration and framework-specific build automation remain unavailable. Preserve databases and uploads; never treat an application update as permission to recreate a database.

## Uninstall

Remove the isolated checkout and virtual environment only after confirming that no site or operator workflow depends on them. The package does not install a system service or write to system directories.

## Seal a verified release

After staging, linking explicitly prepared persistent paths under `shared/`, and verifying the release, an operator may remove write permission bits from the release tree:

```bash
bamdeploy release-verify /var/www/example.com build-002
bamdeploy release-seal /var/www/example.com build-002
```

The command refuses a release that fails its SHA-256 integrity check. It removes write bits from regular files and directories under the release, but deliberately does not follow or change shared-data symlinks. This is a defense against accidental writes, not kernel-enforced immutability: an account with sufficient ownership/privileges can change permissions again. Applications must write persistent runtime data only through explicitly linked shared paths.
