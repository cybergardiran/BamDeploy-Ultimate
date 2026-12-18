# Roadmap

## Phase 1 — safe foundation
- [x] Python package and CLI
- [x] Read-only project scanner and runtime metadata inspection
- [x] ZIP metadata safety inspection and bounded extraction
- [x] JSON reports, unit tests and GitHub Actions CI
- [x] Ubuntu 22.04/24.04 × Python 3.11–3.13 CI matrix
- [x] Read-only Ubuntu host preflight for distro baseline, package-tool presence and basic resources
- [ ] Expand project fixtures and VPS integration tests

## Phase 2 — analysis and TUI
- [x] Textual terminal UI
- [x] Runtime constraint inspection for Node.js, Python, PHP and Ruby
- [x] Lockfile and runtime-manager file discovery (metadata only)
- [x] Detect / plan / support matrix
- [x] Review-only framework dependency/build recipe suggestions for Node.js, Composer/PHP and Python
- [ ] Human-readable guided deployment workflow

## Phase 3 — controlled deployment engine
- [x] Non-mutating deployment plan and target/release-ID validation
- [x] Typed review-only operation manifest and strict policy validator
- [x] Release/shared layout, bounded inactive staging and atomic activation primitives
- [x] SHA-256 source and per-file integrity manifests
- [x] Detached Ed25519 artifact signing and verification
- [x] Explicit shared-path linking
- [x] HTTP health check and guarded rollback primitive
- [x] Read-only systemd/Nginx/Apache/PHP-FPM capability probes
- [x] Nginx static/proxy/PHP-FPM configuration renderer and nginx -t integration test
- [x] Hardened systemd unit renderer
- [x] Root-capable host executor with explicit site-root allowlist, trusted artifact signature, dry-run default, approval gate, non-root ownership check, deployment lock and redacted audit log
- [x] Permission-based release sealing for verified releases (not kernel-enforced immutability)
- [x] Host-side activation gate requiring verified prior release, explicit health URL and automatic rollback on failed readiness check
- [x] Service-aware readiness windows coordinated with release activation and service restart (automated mocked tests; VPS validation still pending)
- [x] Nginx install/validate/reload adapter: root-only, dry-run default, explicit approval, backup/restore and nginx -t before reload
- [x] systemd live adapter with dry-run default, root/approval gates, non-root service account, unit verification, backup and rollback path (mocked failure-path CI tests)
- [ ] systemd adapter validation on disposable Ubuntu VPS with real start/restart and rollback

## Phase 4 — data, domains and operations
- [x] Bounded filesystem backup and restore into a new destination
- [x] PostgreSQL custom-format backup and archive listing verification
- [x] PostgreSQL restore into a new database only, explicit approval and no-overwrite semantics
- [x] Disposable PostgreSQL 16 backup/restore round-trip CI
- [x] PostgreSQL backup-first SQL migration command with verified backup, explicit approval and single-transaction execution
- [x] Read-only PostgreSQL/MySQL/MariaDB database inventory (client-config authentication; no passwords in CLI arguments)\n- [ ] Cross-engine migration orchestration
- [x] Read-only TLS certificate, hostname/trust and expiry inspection CLI
- [x] Read-only DNS A/AAAA preflight and optional expected-address comparison\n- [ ] DNS and certificate issuance/renewal adapters
- [x] One-shot read-only systemd service and HTTP health monitor (no history, alerting or scheduler)
- [ ] Monitoring history, alerting and centralized audit history
- [ ] DirectAdmin adapter through verified official interfaces only

## Phase 5 — release hardening and delivery
- [x] CI build of wheel/source distributions and Twine metadata validation
- [x] Ubuntu 22.04/24.04 and Python 3.11–3.13 automated test matrix
- [x] Nginx parser integration test
- [x] PostgreSQL 16 integration test
- [ ] Full Ubuntu VPS installation and upgrade integration tests
- [x] Host-executor HTTP readiness success/failure injection and automatic rollback tests
- [ ] Full VPS failure injection and end-to-end rollback/restore drill
- [ ] Production installer/updater and signed release pipeline
- [ ] Operational runbook and verified restore drill

Roadmap checkboxes describe implemented code or automated tests, not production readiness. A release must pass VPS integration and rollback drills before it is recommended for a live site.
