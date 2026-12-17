# Security policy

## Current guarantees

- Project scanning is read-only.
- ZIP inspection does not extract archive members.
- Absolute paths and parent-directory traversal are rejected.
- Symlink and encrypted ZIP entries are rejected.
- Entry count, per-file size, aggregate uncompressed size, path depth and compression ratio are bounded.
- Project scripts are never executed.

## Experimental sandbox executor boundary

- Dry-run is the default; applying requires an explicit flag and an existing real sandbox directory.
- The archive must be a regular file located inside that sandbox. The manifest target is remapped to `sandbox-root/site`.
- Only layout initialization, inactive ZIP staging and integrity verification are executable. Activation and all later operations are reported as not executed.
- Audit records contain operation metadata and outcome, not project file contents or environment values; the JSONL file is created with restrictive permissions.
- The executor can verify a detached Ed25519 signature before staging; `--require-signature` makes a trusted public key and signature mandatory. The public key must be pinned/distributed out-of-band.
- This is not a privilege-separated or production deployment executor. Do not point it at a live site.

## Constrained host staging boundary

- The host-stage command refuses effective UID 0 and requires an existing target directory owned by the invoking unprivileged deployment account.
- Every target must be inside an explicitly configured allowed-site-root directory; the manifest is validated against that allowlist.
- A detached Ed25519 signature from an out-of-band trusted public key is mandatory, including for dry-run.
- Dry-run is the default. Applying requires both --apply and --approve-mutations.
- Only release layout initialization, signed inactive archive staging and SHA-256 integrity verification are executable.
- The executor does not activate releases, restart services, install web-server configuration, execute project code, invoke a shell or access databases.
- Audit records contain operation metadata and status only; they are appended with restrictive permissions and no-follow file opening.
- This is a limited staging executor, not a production deployment engine. VPS filesystem, ownership, permissions and failure recovery still require integration tests.

## Nginx configuration planning boundary

- `nginx-config` renders static, loopback reverse-proxy or PHP-FPM server blocks as data only.
- Hostnames, document roots, proxy destinations, PHP-FPM sockets and optional Let's Encrypt paths are validated against narrow allowlists.
- The command never writes under `/etc/nginx`, enables a site, invokes `nginx -t`, changes firewall rules or reloads a service. Operators must review the output and validate it in a controlled environment before any manual installation.

## Requirements for future privileged execution

1. Dry-run plan showing exact target paths and operations.
2. Least-privilege service account and minimal privileged helper.
3. Strict operation allowlist; no arbitrary command execution.
4. Backups and verified restore path before high-risk changes.
5. Explicit approval for migrations, DNS, TLS and service restarts.
6. Structured audit logs with secrets redacted.
7. Atomic release activation and health-check-gated rollback.
8. No credentials in source control, logs or command-line arguments.

Report vulnerabilities privately through GitHub security reporting rather than publishing exploit details.

## Artifact signing

ZIP artifacts can be signed with Ed25519 detached signatures. Private keys are created with restrictive permissions and signing refuses private-key files accessible to group or other users. Public-key trust distribution remains an operator responsibility; never trust a public key supplied alongside an untrusted artifact. Signature verification is an explicit opt-in gate in release staging and sandbox execution; use `--require-signature` to make it mandatory for either path. The default remains compatible with unsigned local test archives.

## Filesystem backups

Filesystem backup archives contain regular files only; symlinks and special files are rejected. Archive creation is size-bounded, validates the generated ZIP and sets mode 0600. Restore uses the ZIP safety validator and requires a new destination; it never merges into or overwrites an existing tree. These backups do not include database state and are not application-consistent snapshots. Protect backup storage because it may contain secrets.

## PostgreSQL backups

PostgreSQL backup uses a fixed `pg_dump` argument list, disables password prompting, never accepts a password as a CLI argument, applies a timeout, and creates a new mode-0600 output. Authentication must be configured through protected libpq mechanisms outside the command line. `verify-postgresql-backup` uses `pg_restore --list`. `restore-postgresql` requires explicit `--confirm-new-database`, accepts only a conservative database identifier, verifies the archive before creating the target, and relies on `CREATE DATABASE` to reject an existing target. Restore uses `--exit-on-error` and `--single-transaction`; it never uses `--clean`, `--create`, `dropdb` or a shell. If restore fails, the newly-created database is intentionally left for inspection and is never automatically dropped. A PostgreSQL 16 disposable-service CI test exercises a real round trip. This does not implement migrations or prove compatibility with a production server.
