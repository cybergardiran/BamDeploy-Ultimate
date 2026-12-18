"""Command-line interface."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from bamdeploy.archive import UnsafeArchiveError, inspect_zip
from bamdeploy.backup import BackupError, create_filesystem_backup, restore_filesystem_backup
from bamdeploy.build_plan import create_build_plan
from bamdeploy.capabilities import probe_host_capabilities
from bamdeploy.database import (
    DatabaseBackupError,
    backup_postgresql,
    restore_postgresql_to_new_database,
    verify_postgresql_backup,
)
from bamdeploy.database_inventory import DatabaseInventoryError, inventory_databases
from bamdeploy.database_migrate import MigrationError, migrate_postgresql_with_backup
from bamdeploy.deployment import DeploymentPlanError, create_deployment_plan
from bamdeploy.dns import DNSCheckError, check_dns_records
from bamdeploy.execution_policy import ExecutionPolicyError, validate_review_manifest
from bamdeploy.executor import SandboxExecutionError, execute_sandbox_manifest
from bamdeploy.health import HealthCheckError
from bamdeploy.host_executor import HostExecutionError, execute_host_staging
from bamdeploy.host_preflight import inspect_ubuntu_host
from bamdeploy.immutability import seal_release
from bamdeploy.monitor import monitor_service
from bamdeploy.nginx_apply import NginxApplyError, apply_nginx_site
from bamdeploy.operations import create_execution_manifest
from bamdeploy.releases import (
    ReleaseError,
    activate_release,
    activate_with_healthcheck,
    initialize_release_layout,
    rollback_release,
    stage_release_from_zip,
    verify_release,
)
from bamdeploy.runtime import inspect_runtime
from bamdeploy.scanner import scan_project
from bamdeploy.service_activation import ServiceActivationError, activate_release_with_systemd
from bamdeploy.shared import link_shared_paths
from bamdeploy.signing import (
    SignatureError,
    generate_ed25519_keypair,
    sign_archive,
    verify_archive_signature,
)
from bamdeploy.systemd import SystemdUnitError, render_systemd_unit
from bamdeploy.systemd_apply import SystemdApplyError, apply_systemd_unit
from bamdeploy.tls import TLSCheckError, check_tls_certificate
from bamdeploy.webserver import WebServerConfigError, render_nginx_site


def write_report(data: dict, output: str | None) -> None:
    rendered = json.dumps(data, indent=2, ensure_ascii=False)
    if output:
        Path(output).write_text(rendered + "\n", encoding="utf-8")
        print(f"Report written: {output}")
    else:
        print(rendered)


def main() -> int:
    parser = argparse.ArgumentParser(prog="bamdeploy", description="Safety-first project inspection")
    sub = parser.add_subparsers(dest="command", required=True)
    for name, help_text in [
        ("scan", "Read-only project stack scan"),
        ("runtime", "Inspect declared runtime constraints without executing commands"),
        ("build-plan", "Suggest framework dependency/build commands without executing them"),
    ]:
        command = sub.add_parser(name, help=help_text)
        command.add_argument("path")
        command.add_argument("--json", dest="output")
    plan = sub.add_parser("plan", help="Create a non-mutating deployment plan")
    plan.add_argument("source")
    plan.add_argument("target")
    plan.add_argument("--release-id", required=True)
    plan.add_argument("--json", dest="output")
    execution_plan = sub.add_parser("execution-plan", help="Create a typed review-only operation manifest; does not execute")
    execution_plan.add_argument("source")
    execution_plan.add_argument("target")
    execution_plan.add_argument("--release-id", required=True)
    execution_plan.add_argument("--archive", required=True)
    execution_plan.add_argument("--json", dest="output")
    validate_manifest = sub.add_parser("validate-manifest", help="Validate a review-only manifest without executing it")
    validate_manifest.add_argument("manifest", help="JSON file produced by execution-plan")
    validate_manifest.add_argument("--allowed-site-root", action="append", help="Approved site root; repeat to allow multiple roots")
    sandbox_exec = sub.add_parser("sandbox-execute", help="Dry-run or apply the supported staging subset inside an existing sandbox")
    sandbox_exec.add_argument("manifest", help="JSON file produced by execution-plan")
    sandbox_exec.add_argument("--sandbox-root", required=True, help="Existing isolated directory; archive must be inside it")
    sandbox_exec.add_argument("--apply", action="store_true", help="Actually create layout, stage and verify inside the sandbox")
    sandbox_exec.add_argument("--actor", default="local-operator")
    sandbox_exec.add_argument("--public-key", help="Out-of-band trusted Ed25519 public key")
    sandbox_exec.add_argument("--signature", help="Detached signature for the staged ZIP")
    sandbox_exec.add_argument("--require-signature", action="store_true", help="Require a valid detached signature before staging")
    deploy_zip = sub.add_parser("deploy-zip", help="One-command signed ZIP staging; dry-run by default, explicit approval required to mutate")
    deploy_zip.add_argument("source", help="Project source directory used to validate the deployment plan")
    deploy_zip.add_argument("target", help="Existing site root inside an approved site-root allowlist")
    deploy_zip.add_argument("archive", help="Signed ZIP release artifact")
    deploy_zip.add_argument("--release-id", required=True)
    deploy_zip.add_argument("--allowed-site-root", action="append", required=True, help="Pre-approved existing site root; repeat as needed")
    deploy_zip.add_argument("--public-key", required=True, help="Out-of-band trusted Ed25519 public key")
    deploy_zip.add_argument("--signature", required=True, help="Detached signature for the ZIP artifact")
    deploy_zip.add_argument("--apply", action="store_true", help="Stage and verify the release")
    deploy_zip.add_argument("--approve-mutations", action="store_true", help="Explicitly approve filesystem mutations")
    deploy_zip.add_argument("--activate", action="store_true", help="Activate only with an explicit health URL and rollback target")
    deploy_zip.add_argument("--health-url", help="Explicit HTTP(S) readiness endpoint; required with --activate")
    deploy_zip.add_argument("--health-timeout", type=float, default=5.0)
    deploy_zip.add_argument("--actor", default="local-operator")
    host_exec = sub.add_parser("host-stage", help="Dry-run or deploy a signed release; supports root with allowlist, approval and health-guarded activation")
    host_exec.add_argument("manifest", help="JSON file produced by execution-plan")
    host_exec.add_argument("--allowed-site-root", action="append", required=True, help="Pre-approved existing site root; repeat as needed")
    host_exec.add_argument("--public-key", required=True, help="Out-of-band trusted Ed25519 public key")
    host_exec.add_argument("--signature", required=True, help="Detached signature for the ZIP artifact")
    host_exec.add_argument("--apply", action="store_true", help="Actually initialize, stage and verify")
    host_exec.add_argument("--approve-mutations", action="store_true", help="Explicitly approve filesystem mutations when using --apply")
    host_exec.add_argument("--activate", action="store_true", help="Activate only after staging and verification, with automatic rollback on failed health check")
    host_exec.add_argument("--health-url", help="Explicit HTTP(S) readiness endpoint; required with --activate")
    host_exec.add_argument("--health-timeout", type=float, default=5.0)
    host_exec.add_argument("--actor", default="local-operator")
    init_release = sub.add_parser("release-init", help="Create releases/shared directories without deleting data")
    init_release.add_argument("site_root")
    stage = sub.add_parser("release-stage", help="Safely extract a ZIP into a new inactive release")
    stage.add_argument("site_root")
    stage.add_argument("archive")
    stage.add_argument("--release-id", required=True)
    stage.add_argument("--public-key", help="Trusted Ed25519 public key for archive verification")
    stage.add_argument("--signature", help="Detached signature envelope for the archive")
    stage.add_argument("--require-signature", action="store_true", help="Refuse staging unless a valid detached signature is supplied")
    verify = sub.add_parser("release-verify", help="Verify staged release files against SHA-256 manifest")
    verify.add_argument("site_root")
    verify.add_argument("release_id")
    seal = sub.add_parser("release-seal", help="Remove write bits from a verified release; shared data is not changed")
    seal.add_argument("site_root")
    seal.add_argument("release_id")
    shared = sub.add_parser("release-link-shared", help="Link explicit existing shared paths into a staged release")
    shared.add_argument("site_root")
    shared.add_argument("release_id")
    shared.add_argument("--path", action="append", required=True, help="Relative path under shared/; repeat for multiple paths")
    activate = sub.add_parser("release-activate", help="Atomically activate an already-staged release")
    activate.add_argument("site_root")
    activate.add_argument("release_id")
    health_activate = sub.add_parser("release-health-activate", help="Activate, check HTTP health, and roll back on failure")
    health_activate.add_argument("site_root")
    health_activate.add_argument("release_id")
    health_activate.add_argument("--url", required=True, help="Explicit HTTP(S) health endpoint")
    health_activate.add_argument("--timeout", type=float, default=5.0)
    rollback = sub.add_parser("release-rollback", help="Restore a prior release with concurrency guard")
    rollback.add_argument("site_root")
    rollback.add_argument("--expected-current", required=True)
    rollback.add_argument("--previous", required=True)
    keygen = sub.add_parser("keygen", help="Generate an Ed25519 signing keypair; private key is created mode 0600")
    keygen.add_argument("--private-key", required=True)
    keygen.add_argument("--public-key", required=True)
    sign = sub.add_parser("sign-archive", help="Sign a ZIP artifact with a trusted Ed25519 private key")
    sign.add_argument("archive")
    sign.add_argument("--private-key", required=True)
    sign.add_argument("--signature", required=True)
    verify_sig = sub.add_parser("verify-signature", help="Verify a detached Ed25519 signature against a trusted public key")
    verify_sig.add_argument("archive")
    verify_sig.add_argument("--public-key", required=True)
    verify_sig.add_argument("--signature", required=True)
    pg_migrate = sub.add_parser("migrate-postgresql", help="Dry-run or apply a SQL migration only after a verified PostgreSQL backup")
    pg_migrate.add_argument("migration", help="Reviewed UTF-8 .sql file")
    pg_migrate.add_argument("backup_output", help="New absolute path for pre-migration custom-format backup")
    pg_migrate.add_argument("--host", required=True)
    pg_migrate.add_argument("--port", type=int, default=5432)
    pg_migrate.add_argument("--username", required=True)
    pg_migrate.add_argument("--database", required=True)
    pg_migrate.add_argument("--timeout", type=int, default=1800)
    pg_migrate.add_argument("--apply", action="store_true")
    pg_migrate.add_argument("--approve-migration", action="store_true")
    pg_migrate.add_argument("--actor", default="local-operator")
    pg_backup = sub.add_parser("backup-postgresql", help="Create a PostgreSQL custom-format backup using pg_dump")
    pg_backup.add_argument("output")
    pg_backup.add_argument("--host", required=True)
    pg_backup.add_argument("--port", type=int, default=5432)
    pg_backup.add_argument("--username", required=True)
    pg_backup.add_argument("--database", required=True)
    pg_backup.add_argument("--timeout", type=int, default=1800)
    pg_verify = sub.add_parser("verify-postgresql-backup", help="Read-only archive listing check using pg_restore --list")
    pg_verify.add_argument("backup")
    pg_verify.add_argument("--timeout", type=int, default=120)
    pg_restore = sub.add_parser("restore-postgresql", help="Restore only into a newly-created database; never drops or overwrites")
    pg_restore.add_argument("backup")
    pg_restore.add_argument("--host", required=True)
    pg_restore.add_argument("--port", type=int, default=5432)
    pg_restore.add_argument("--username", required=True)
    pg_restore.add_argument("--database", required=True, help="Name for the new target database")
    pg_restore.add_argument("--confirm-new-database", action="store_true", help="Explicitly approve creation of a new database")
    pg_restore.add_argument("--timeout", type=int, default=1800)
    backup = sub.add_parser("backup-files", help="Create a verified bounded ZIP backup of a filesystem tree (no databases)")
    backup.add_argument("source")
    backup.add_argument("destination")
    restore = sub.add_parser("restore-files", help="Restore a verified ZIP backup into a new destination; never overwrites")
    restore.add_argument("backup")
    restore.add_argument("destination")
    systemd_unit = sub.add_parser("systemd-unit", help="Render a hardened review-only systemd service unit; does not install or start")
    systemd_unit.add_argument("unit_name")
    systemd_unit.add_argument("--user", required=True)
    systemd_unit.add_argument("--group", required=True)
    systemd_unit.add_argument("--working-directory", required=True)
    systemd_unit.add_argument("--executable", required=True)
    systemd_unit.add_argument("--arg", action="append", default=[])
    systemd_unit.add_argument("--read-write-path", action="append", default=[])
    systemd_unit.add_argument("--environment-file")
    systemd_apply = sub.add_parser("systemd-apply", help="Dry-run or install/start a hardened non-root systemd service")
    systemd_apply.add_argument("unit_name")
    systemd_apply.add_argument("--user", required=True)
    systemd_apply.add_argument("--group", required=True)
    systemd_apply.add_argument("--working-directory", required=True)
    systemd_apply.add_argument("--executable", required=True)
    systemd_apply.add_argument("--arg", action="append", default=[])
    systemd_apply.add_argument("--read-write-path", action="append", default=[])
    systemd_apply.add_argument("--environment-file")
    systemd_apply.add_argument("--apply", action="store_true")
    systemd_apply.add_argument("--approve-mutations", action="store_true")
    systemd_apply.add_argument("--replace-existing", action="store_true")
    systemd_apply.add_argument("--enable", action="store_true", help="Enable service at boot; requires --apply and approval")
    systemd_apply.add_argument("--actor", default="local-operator")
    service_activate = sub.add_parser("release-systemd-activate", help="Activate a verified release with systemd restart and HTTP readiness rollback")
    service_activate.add_argument("site_root")
    service_activate.add_argument("release_id")
    service_activate.add_argument("--unit", required=True, help="Explicit systemd .service unit name")
    service_activate.add_argument("--health-url", required=True, help="Explicit HTTP(S) readiness endpoint")
    service_activate.add_argument("--readiness-timeout", type=float, default=30.0)
    service_activate.add_argument("--probe-interval", type=float, default=1.0)
    service_activate.add_argument("--request-timeout", type=float, default=2.0)
    service_activate.add_argument("--apply", action="store_true")
    service_activate.add_argument("--approve-mutations", action="store_true")
    dns_check = sub.add_parser("dns-check", help="Read-only DNS A/AAAA preflight; optionally compare expected server IPs")
    dns_check.add_argument("hostname")
    dns_check.add_argument("--expected-address", action="append", default=[], help="Expected server IP; repeat for multiple addresses")
    tls_check = sub.add_parser("tls-check", help="Read-only TLS certificate and expiry check; does not issue or renew certificates")
    tls_check.add_argument("hostname")
    tls_check.add_argument("--port", type=int, default=443)
    tls_check.add_argument("--timeout", type=float, default=5.0)
    tls_check.add_argument("--warn-days", type=int, default=30)
    nginx = sub.add_parser("nginx-config", help="Render a review-only Nginx site config; does not write or reload")
    nginx.add_argument("domain")
    nginx.add_argument("document_root")
    nginx.add_argument("--mode", choices=["static", "proxy", "php-fpm"], default="static")
    nginx.add_argument("--upstream-host", default="127.0.0.1")
    nginx.add_argument("--upstream-port", type=int)
    nginx.add_argument("--php-socket")
    nginx.add_argument("--certificate")
    nginx.add_argument("--private-key")
    nginx.add_argument("--json", dest="output")
    nginx_apply = sub.add_parser("nginx-apply", help="Dry-run or install an Nginx site; root and explicit approval required to apply")
    nginx_apply.add_argument("domain")
    nginx_apply.add_argument("document_root")
    nginx_apply.add_argument("--mode", choices=["static", "proxy", "php-fpm"], default="static")
    nginx_apply.add_argument("--upstream-host", default="127.0.0.1")
    nginx_apply.add_argument("--upstream-port", type=int)
    nginx_apply.add_argument("--php-socket")
    nginx_apply.add_argument("--certificate")
    nginx_apply.add_argument("--private-key")
    nginx_apply.add_argument("--apply", action="store_true")
    nginx_apply.add_argument("--approve-mutations", action="store_true")
    nginx_apply.add_argument("--replace-existing", action="store_true")
    nginx_apply.add_argument("--actor", default="local-operator")
    db_inventory = sub.add_parser("db-inventory", help="Read-only PostgreSQL/MySQL database inventory; credentials come from client config")
    db_inventory.add_argument("--engine", choices=["postgresql", "mysql", "mariadb"], required=True)
    db_inventory.add_argument("--host", default="localhost")
    db_inventory.add_argument("--port", type=int)
    db_inventory.add_argument("--username")
    db_inventory.add_argument("--timeout", type=int, default=15)
    sub.add_parser("doctor", help="Read-only host capability report; no service or config changes")
    sub.add_parser("host-preflight", help="Read-only Ubuntu compatibility and resource preflight; installs nothing")
    monitor = sub.add_parser("monitor", help="One-shot read-only systemd and optional HTTP health check")
    monitor.add_argument("--unit", required=True, help="Explicit systemd .service unit name")
    monitor.add_argument("--health-url", help="Optional HTTP(S) health endpoint")
    monitor.add_argument("--timeout", type=float, default=5.0)
    sub.add_parser("tui", help="Launch the interactive terminal inspector")
    archive = sub.add_parser("inspect-zip", help="Inspect ZIP without extracting")
    archive.add_argument("path")
    archive.add_argument("--json", dest="output")
    args = parser.parse_args()

    if args.command in {"keygen", "sign-archive", "verify-signature"}:
        try:
            if args.command == "keygen":
                result = generate_ed25519_keypair(args.private_key, args.public_key)
            elif args.command == "sign-archive":
                result = sign_archive(args.archive, args.private_key, args.signature)
            else:
                result = verify_archive_signature(args.archive, args.public_key, args.signature)
            write_report(result, None)
        except (SignatureError, OSError) as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 2
        return 0

    if args.command == "migrate-postgresql":
        try:
            result = migrate_postgresql_with_backup(
                args.migration, args.backup_output, host=args.host,
                port=args.port, username=args.username, database=args.database,
                apply=args.apply, approve_migration=args.approve_migration,
                timeout=args.timeout, actor=args.actor,
            )
            write_report(result, None)
        except (MigrationError, DatabaseBackupError, OSError) as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 2
        return 0

    if args.command == "backup-postgresql":
        try:
            result = backup_postgresql(args.output, host=args.host, port=args.port, username=args.username, database=args.database, timeout=args.timeout)
            write_report(result, None)
        except (DatabaseBackupError, OSError) as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 2
        return 0

    if args.command == "restore-postgresql":
        try:
            result = restore_postgresql_to_new_database(
                args.backup, host=args.host, port=args.port, username=args.username,
                database=args.database, confirm_new_database=args.confirm_new_database,
                timeout=args.timeout,
            )
            write_report(result, None)
        except (DatabaseBackupError, OSError) as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 2
        return 0

    if args.command == "verify-postgresql-backup":
        try:
            write_report(verify_postgresql_backup(args.backup, timeout=args.timeout), None)
        except (DatabaseBackupError, OSError) as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 2
        return 0

    if args.command == "backup-files":
        try:
            write_report(create_filesystem_backup(args.source, args.destination), None)
        except (BackupError, OSError, ValueError) as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 2
        return 0

    if args.command == "restore-files":
        try:
            write_report(restore_filesystem_backup(args.backup, args.destination), None)
        except (BackupError, OSError, ValueError) as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 2
        return 0

    if args.command == "systemd-unit":
        try:
            write_report(render_systemd_unit(
                args.unit_name, user=args.user, group=args.group,
                working_directory=args.working_directory, executable=args.executable,
                arguments=args.arg, read_write_paths=args.read_write_path,
                environment_file=args.environment_file,
            ), None)
        except (SystemdUnitError, OSError) as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 2
        return 0

    if args.command == "release-systemd-activate":
        try:
            result = activate_release_with_systemd(
                args.site_root, args.release_id, unit_name=args.unit,
                health_url=args.health_url, apply=args.apply,
                approve_mutations=args.approve_mutations,
                readiness_timeout=args.readiness_timeout,
                probe_interval=args.probe_interval,
                request_timeout=args.request_timeout,
            )
            write_report(result, None)
        except (ServiceActivationError, OSError) as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 2
        return 0

    if args.command == "systemd-apply":
        try:
            result = apply_systemd_unit(
                args.unit_name, user=args.user, group=args.group,
                working_directory=args.working_directory, executable=args.executable,
                arguments=args.arg, read_write_paths=args.read_write_path,
                environment_file=args.environment_file, apply=args.apply,
                approve_mutations=args.approve_mutations,
                replace_existing=args.replace_existing, enable=args.enable,
                actor=args.actor,
            )
            write_report(result, None)
        except (SystemdApplyError, SystemdUnitError, OSError) as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 2
        return 0

    if args.command == "nginx-config":
        try:
            result = render_nginx_site(
                args.domain, args.document_root, mode=args.mode,
                upstream_host=args.upstream_host, upstream_port=args.upstream_port,
                php_socket=args.php_socket, certificate=args.certificate,
                private_key=args.private_key,
            )
            write_report(result, args.output)
        except (WebServerConfigError, OSError) as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 2
        return 0

    if args.command == "nginx-apply":
        try:
            result = apply_nginx_site(
                args.domain, args.document_root, mode=args.mode,
                upstream_host=args.upstream_host, upstream_port=args.upstream_port,
                php_socket=args.php_socket, certificate=args.certificate,
                private_key=args.private_key, apply=args.apply,
                approve_mutations=args.approve_mutations,
                replace_existing=args.replace_existing, actor=args.actor,
            )
            write_report(result, None)
        except (NginxApplyError, WebServerConfigError, OSError) as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 2
        return 0

    if args.command == "dns-check":
        try:
            result = check_dns_records(
                args.hostname, expected_addresses=tuple(args.expected_address),
            )
            write_report(result, None)
            return 1 if result["status"] == "mismatch" else 0
        except DNSCheckError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 2

    if args.command == "tls-check":
        try:
            result = check_tls_certificate(
                args.hostname, port=args.port, timeout=args.timeout,
                warn_days=args.warn_days,
            )
            write_report(result, None)
            return 1 if result["certificate_status"] != "valid" else 0
        except TLSCheckError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 2

    if args.command == "build-plan":
        try:
            write_report(create_build_plan(args.path), args.output)
        except (OSError, ValueError) as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 2
        return 0

    if args.command == "db-inventory":
        try:
            write_report(inventory_databases(
                args.engine, host=args.host, port=args.port,
                username=args.username, timeout=args.timeout,
            ), None)
        except (DatabaseInventoryError, OSError) as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 2
        return 0

    if args.command == "doctor":
        write_report(probe_host_capabilities(), None)
        return 0

    if args.command == "host-preflight":
        write_report(inspect_ubuntu_host(), None)
        return 0

    if args.command == "monitor":
        try:
            report = monitor_service(args.unit, health_url=args.health_url, timeout=args.timeout)
            write_report(report, None)
            return 0 if report["healthy"] else 1
        except (ValueError, HealthCheckError, OSError) as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 2

    if args.command == "tui":
        from bamdeploy.tui import main as tui_main
        tui_main()
        return 0

    try:
        if args.command == "deploy-zip":
            manifest = create_execution_manifest(args.source, args.target, args.release_id, args.archive)
            write_report(execute_host_staging(
                manifest, allowed_site_roots=tuple(args.allowed_site_root),
                public_key=args.public_key, signature=args.signature,
                apply=args.apply, approve_mutations=args.approve_mutations,
                activate=args.activate, health_url=args.health_url,
                health_timeout=args.health_timeout, actor=args.actor,
            ), None)
        elif args.command == "host-stage":
            manifest_path = Path(args.manifest)
            if manifest_path.is_symlink() or not manifest_path.is_file():
                raise HostExecutionError("Manifest must be an existing regular, non-symlink file.")
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            write_report(execute_host_staging(
                manifest, allowed_site_roots=tuple(args.allowed_site_root),
                public_key=args.public_key, signature=args.signature,
                apply=args.apply, approve_mutations=args.approve_mutations,
                activate=args.activate, health_url=args.health_url,
                health_timeout=args.health_timeout, actor=args.actor,
            ), None)
        elif args.command == "validate-manifest":
            manifest_path = Path(args.manifest)
            if manifest_path.is_symlink() or not manifest_path.is_file():
                raise ExecutionPolicyError("Manifest must be an existing regular, non-symlink file.")
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            write_report(validate_review_manifest(manifest, allowed_site_roots=tuple(args.allowed_site_root) if args.allowed_site_root else None), None)
        elif args.command == "sandbox-execute":
            manifest_path = Path(args.manifest)
            if manifest_path.is_symlink() or not manifest_path.is_file():
                raise SandboxExecutionError("Manifest must be an existing regular, non-symlink file.")
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            write_report(execute_sandbox_manifest(
                manifest, args.sandbox_root, apply=args.apply, actor=args.actor,
                public_key=args.public_key, signature=args.signature,
                require_signature=args.require_signature,
            ), None)
        elif args.command == "execution-plan":
            write_report(create_execution_manifest(args.source, args.target, args.release_id, args.archive), args.output)
        elif args.command == "release-stage":
            signature_result = None
            if args.require_signature or args.public_key or args.signature:
                if not args.public_key or not args.signature:
                    raise SignatureError("Both --public-key and --signature are required.")
                signature_result = verify_archive_signature(args.archive, args.public_key, args.signature)
            staged = stage_release_from_zip(args.site_root, args.archive, args.release_id)
            if signature_result:
                staged["signature"] = signature_result
            write_report(staged, None)
        elif args.command == "release-init":
            write_report(initialize_release_layout(args.site_root), None)
        elif args.command == "release-link-shared":
            write_report(link_shared_paths(args.site_root, args.release_id, args.path), None)
        elif args.command == "release-verify":
            report = verify_release(args.site_root, args.release_id)
            write_report(report, None)
            if not report["valid"]:
                return 1
        elif args.command == "release-seal":
            write_report(seal_release(args.site_root, args.release_id), None)
        elif args.command == "release-activate":
            write_report(activate_release(args.site_root, args.release_id), None)
        elif args.command == "release-health-activate":
            report = activate_with_healthcheck(args.site_root, args.release_id, args.url, timeout=args.timeout)
            write_report(report, None)
            if report["rolled_back"]:
                return 1
        elif args.command == "release-rollback":
            write_report(rollback_release(args.site_root, expected_current_release=args.expected_current, previous_release=args.previous), None)
        elif args.command == "scan":
            write_report(scan_project(args.path), args.output)
        elif args.command == "runtime":
            write_report(inspect_runtime(args.path), args.output)
        elif args.command == "plan":
            write_report(create_deployment_plan(args.source, args.target, args.release_id), args.output)
        else:
            write_report(inspect_zip(args.path), args.output)
    except (OSError, ValueError, UnsafeArchiveError, DeploymentPlanError, ReleaseError, SandboxExecutionError, HostExecutionError, ExecutionPolicyError, SignatureError, json.JSONDecodeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
