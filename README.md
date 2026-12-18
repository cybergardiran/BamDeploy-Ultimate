# BamDeploy Ultimate

Safety-first Linux project inspection, signed release staging, and guarded deployment operations. Core operations are dry-run by default; real VPS acceptance is still required before production use.

## Current milestone: 0.2.0 — analysis, safe staging and release primitives

- Read-only stack detection for common project manifests and framework dependencies.
- Declared runtime constraints from Node, Python, PHP and Ruby metadata, plus lockfile and runtime-manager file discovery.
- Interactive Textual terminal inspector.
- ZIP safety inspection and bounded extraction into a new inactive release.
- JSON reports, unit tests and GitHub Actions CI.
- Read-only host capability doctor for systemd, Nginx, Apache and PHP-FPM binary/version presence.
- Read-only Ubuntu host preflight and one-shot systemd/HTTP health monitor (no provisioning or service mutations).\n- Read-only PostgreSQL, MySQL and MariaDB database inventory using client-side credential files; no passwords in CLI arguments.
- Review-only framework build recipe planner for Node.js, Composer/PHP and Python projects; never executes project commands.
- Typed, review-only execution manifests with a strict operation allowlist, deterministic operation IDs, approval requirements and no shell execution.
- Release/shared layout, atomic activation and guarded manual rollback primitives.
- Explicit shared-file and shared-directory symlinks for staged releases; no automatic copying or deletion.
- SHA-256 source-archive and per-file manifests, with a verifier that detects missing, extra, modified files and unsafe symlinks.
- HTTP health-guarded activation: verifies the staged release, requires a prior active release, checks an explicit endpoint, and automatically rolls back on unhealthy responses.
- Constrained host executor: supports root and non-root execution; dry-run by default; requires a trusted Ed25519 signature, an explicit site-root allowlist and approval for mutations. It can stage and verify an inactive release, and optionally activate it only with an explicit HTTP(S) health URL and automatic rollback on failure.
- Guarded Nginx and systemd adapters with explicit approval, preflight validation and rollback attempts.
- systemd-coordinated release activation: verifies candidate and rollback releases, switches the managed release pointer, restarts/starts one named service, checks HTTP readiness and attempts release/service rollback on failure.

**Still not implemented:** DNS automation, ACME/Let's Encrypt issuance and renewal, DirectAdmin integration, complete multi-site orchestration, framework-specific build/dependency recipes, unattended production host bootstrap/update, centralized monitoring and full VPS rollback/restore drills. `tls-check` only inspects an existing publicly trusted certificate; it does not issue, renew or install one. The local checkout installer is available, but it is not a complete server provisioning system. PostgreSQL SQL migrations now have a separate backup-first command: it creates and verifies a fresh custom-format backup, then runs the reviewed SQL file in one transaction only after explicit approval. `nginx-config` and `systemd-unit` remain render-only commands. Separate `nginx-apply` and `systemd-apply` commands provide guarded live operations: dry-run by default, root-only apply, explicit approval, backups, validation before activation and rollback attempts on failure. Nginx is tested with `nginx -t` before reload. systemd units run as an existing non-root service account and are checked with `systemd-analyze verify` before start/restart. These adapters have automated unit/integration coverage (including mocked failure paths) but have not yet been validated on a disposable VPS with real systemd, Nginx and application traffic. `execution-plan` is review-only. `validate-manifest` checks its digest, exact operation sequence, deterministic IDs, approval flags, archive/source paths and optional configured site-root allowlist; it never executes an operation. `sandbox-execute` can apply only the first three operations (layout, inactive ZIP staging and integrity verification) inside an existing isolated sandbox; it never activates a release. It rejects archives outside the sandbox and does not provide production deployment. The host doctor only checks binary presence/version; it does not validate server configuration, service state or Ubuntu compatibility. Do not use this milestone to deploy production workloads.

## Requirements

Python 3.11+. The terminal interface uses Textual. No API key, GitHub password, server credential or external service is needed for inspection.

## Development

```bash
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e ".[dev]"
pytest
ruff check .
```

## CLI

```bash
bamdeploy backup-postgresql /secure/backups/app.dump --host 127.0.0.1 --username bamdeploy_backup --database appdb
bamdeploy verify-postgresql-backup /secure/backups/app.dump
# Migration is dry-run by default; apply requires a verified backup and explicit approval:
bamdeploy migrate-postgresql ./migrations/001.sql /secure/backups/app-before.dump --host 127.0.0.1 --username bamdeploy --database appdb
bamdeploy migrate-postgresql ./migrations/001.sql /secure/backups/app-before.dump --host 127.0.0.1 --username bamdeploy --database appdb --apply --approve-migration
# Only to a brand-new database; explicit approval is mandatory:
bamdeploy restore-postgresql /secure/backups/app.dump --host 127.0.0.1 --username bamdeploy_restore --database appdb_restore --confirm-new-database
bamdeploy backup-files /path/to/data /secure/backups/data.zip
bamdeploy restore-files /secure/backups/data.zip /path/to/new-restore
bamdeploy doctor  # read-only host capability report
bamdeploy host-preflight  # read-only Ubuntu baseline and resource inventory
bamdeploy build-plan /path/to/project  # suggested dependency/build steps; does not execute
bamdeploy monitor --unit catalog.service --health-url https://catalog.example.com/health  # one-shot read-only health report
bamdeploy monitor --unit catalog.service --health-url https://catalog.example.com/health  # one-shot read-only health report
bamdeploy tls-check example.com  # read-only TLS chain/hostname/expiry check
bamdeploy nginx-config shop.example.com /var/www/shop.example.com/current/public
# Nginx live adapter defaults to dry-run; applying requires root and explicit approval:
bamdeploy nginx-apply shop.example.com /var/www/shop.example.com/current/public
bamdeploy nginx-apply shop.example.com /var/www/shop.example.com/current/public --apply --approve-mutations
bamdeploy systemd-unit catalog.service --user catalog --group catalog --working-directory /var/www/catalog/current --executable /usr/bin/node --arg server.js --arg=--port=3100 --read-write-path /var/www/catalog/shared/storage --environment-file /etc/bamdeploy/env/catalog/app.env
# systemd live adapter defaults to dry-run; apply starts/restarts a non-root service:
bamdeploy systemd-apply catalog.service --user catalog --group catalog --working-directory /var/www/catalog/current --executable /usr/bin/node --arg server.js
bamdeploy systemd-apply catalog.service --user catalog --group catalog --working-directory /var/www/catalog/current --executable /usr/bin/node --arg server.js --apply --approve-mutations --enable
# Coordinate a verified release switch with one service and an HTTP readiness window (dry-run by default):
bamdeploy release-systemd-activate /var/www/catalog build-2026-12-17 --unit catalog.service --health-url https://catalog.example.com/health
# Apply only after reviewing the plan; requires root and explicit approval:
sudo bamdeploy release-systemd-activate /var/www/catalog build-2026-12-17 --unit catalog.service --health-url https://catalog.example.com/health --apply --approve-mutations
bamdeploy nginx-config app.example.com /var/www/app.example.com/current/public --mode proxy --upstream-port 3000
bamdeploy nginx-config cms.example.com /var/www/cms.example.com/current/public --mode php-fpm --php-socket /run/php/php8.3-fpm.sock
bamdeploy keygen --private-key ./signing/private.pem --public-key ./signing/public.pem
bamdeploy sign-archive ./release.zip --private-key ./signing/private.pem --signature ./release.zip.sig
bamdeploy verify-signature ./release.zip --public-key ./signing/public.pem --signature ./release.zip.sig
bamdeploy execution-plan /path/to/project /var/www/example.com --release-id build-001 --archive /path/to/site.zip
bamdeploy validate-manifest ./manifest.json --allowed-site-root /var/www
# One-command signed ZIP workflow (dry-run by default; no manifest file needed):
bamdeploy deploy-zip /path/to/project /var/www/example.com /path/to/site.zip --release-id build-003 --allowed-site-root /var/www --public-key ./signing/public.pem --signature ./site.zip.sig
# Apply staging only after reviewing the dry-run:
bamdeploy deploy-zip /path/to/project /var/www/example.com /path/to/site.zip --release-id build-003 --allowed-site-root /var/www --public-key ./signing/public.pem --signature ./site.zip.sig --apply --approve-mutations
# Optional health-guarded activation (requires an existing active release):
bamdeploy deploy-zip /path/to/project /var/www/example.com /path/to/site.zip --release-id build-003 --allowed-site-root /var/www --public-key ./signing/public.pem --signature ./site.zip.sig --apply --approve-mutations --activate --health-url https://example.com/health

# Host-side signed staging; first run is a dry-run:
bamdeploy host-stage ./manifest.json --allowed-site-root /var/www --public-key ./signing/public.pem --signature ./site.zip.sig
# Apply only after reviewing the plan and target ownership:
bamdeploy host-stage ./manifest.json --allowed-site-root /var/www --public-key ./signing/public.pem --signature ./site.zip.sig --apply --approve-mutations
# Optional activation: requires an existing active release and a real readiness endpoint:
bamdeploy host-stage ./manifest.json --allowed-site-root /var/www --public-key ./signing/public.pem --signature ./site.zip.sig --apply --approve-mutations --activate --health-url https://example.com/health
bamdeploy scan /path/to/project
bamdeploy runtime /path/to/project
bamdeploy inspect-zip /path/to/archive.zip
bamdeploy plan /path/to/project /var/www/example.com --release-id build-001
bamdeploy release-init /var/www/example.com
bamdeploy release-stage /var/www/example.com /path/to/site.zip --release-id build-002 --public-key ./signing/public.pem --signature ./site.zip.sig --require-signature
bamdeploy release-verify /var/www/example.com build-002
# After intentionally preparing persistent data under shared/:
bamdeploy release-link-shared /var/www/example.com build-002 --path .env --path storage --path public/uploads
bamdeploy release-activate /var/www/example.com build-002
# Or activate with a health check and automatic rollback (requires an existing active release):
bamdeploy release-health-activate /var/www/example.com build-002 --url https://example.com/health --timeout 5
bamdeploy release-rollback /var/www/example.com --expected-current build-002 --previous build-001
bamdeploy tui
```

Scanning reads metadata only. It does not execute project code, invoke package managers or install runtimes. ZIP inspection is read-only. release-stage extracts only validated regular files into a brand-new inactive release and writes a SHA-256 manifest for the source ZIP and extracted files; it never activates the release or executes project code. release-verify detects file drift and permits only symlinks resolving inside shared/. release-health-activate verifies the staged release, atomically switches current, checks the explicit HTTP(S) endpoint without following redirects, and restores the previous release on a failed check. It requires an already active release; it does not restart services, modify web-server configuration, or guarantee application-level correctness. The manifest is stored with the release, so it is not a publisher signature and cannot authenticate a maliciously replaced manifest. release-link-shared creates links only for explicitly named paths that already exist under shared/; it refuses existing release paths and symlink components, and never copies, moves or deletes persistent data. Populate shared/ deliberately before linking, and verify application-specific storage paths before activation. Runtime constraints are reported as declarations, not verified installed versions.

Artifact signing uses Ed25519 detached signatures; the public key must be trusted out-of-band. `release-stage` and `sandbox-execute` can require a valid signature with `--require-signature`. The sandbox executor requires an existing real directory as its root. It maps the manifest target to `sandbox-root/site`, logs only operation metadata (not file contents or environment values) to `.bamdeploy/audit.jsonl`, and does not execute activation, health checks, build scripts, shell commands, service changes or database operations. For supply-chain protection, `sandbox-execute` accepts `--public-key` and `--signature`; `--require-signature` refuses to stage unless the archive verifies against that out-of-band trusted Ed25519 public key. Signature verification occurs before any sandbox mutation. This remains an experimental sandbox-only executor, not a production VPS deployment mechanism. `host-stage` is a separate constrained host-side release path: it supports root and non-root execution, validates the review manifest against explicit `--allowed-site-root` values, and requires a detached signature from an out-of-band trusted key. It is dry-run by default; `--apply` also requires `--approve-mutations`. Optional `--activate` additionally requires an explicit HTTP(S) health URL and an existing active release for rollback. It records redacted operation metadata in `.bamdeploy/audit.jsonl`. It never runs project build scripts, shell commands or database migrations. Live Nginx and systemd changes are handled only by their separate explicitly approved adapters. `release-systemd-activate` additionally coordinates a release pointer switch with service readiness and rollback; see [the systemd activation runbook](docs/SYSTEMD-RELEASE-ACTIVATION.md). These features remain unvalidated on a real disposable VPS and are not yet a complete production installer or VPS-validated deployer.

See [Architecture](docs/ARCHITECTURE.md), [Security](docs/SECURITY.md), and [Roadmap](docs/ROADMAP.md).
