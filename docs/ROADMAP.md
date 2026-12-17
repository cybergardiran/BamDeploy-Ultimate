# Roadmap

## Phase 1 — safe foundation
- [x] Python package and CLI
- [x] Read-only project scanner
- [x] ZIP metadata safety inspector
- [x] JSON reports, tests and CI
- [x] Add Ubuntu 22.04/24.04 × Python 3.11–3.13 CI matrix
- [ ] Expand project fixtures and VPS integration tests

## Phase 2 — analysis and TUI
- [x] Textual terminal UI
- [x] Runtime constraint inspection for Node.js, Python, PHP and Ruby metadata
- [x] Read-only lockfile and runtime-manager file discovery (metadata presence only; no dependency resolution)
- [x] Explicit detect / plan / deploy support matrix (see docs/SUPPORT_MATRIX.md)
- [ ] Human-readable deployment plan; no server mutation yet

## Phase 3 — controlled deployment engine
- [x] Strict review-manifest validation CLI: digest, operation IDs, approval flags, symlink checks and optional configured site-root allowlist; validation only\n- [x] Strict review-manifest validation: digest, typed operation IDs, duplicate rejection, approval flags, symlink checks and configured site-root boundary (no privileged execution)\n- [x] Non-mutating deployment plan and target/release-ID validation
- [x] Release/shared directory layout and atomic current symlink activation (unit tests pass on Python 3.11–3.13)
- [x] Bounded ZIP extraction into new inactive release directories (validated paths, file types, size limits; CI passed on Python 3.11–3.13)
- [x] SHA-256 source and per-file manifests with drift verification (CI passed on Python 3.11–3.13)
- [ ] Immutable release content policy
- [x] Detached Ed25519 artifact signing, trusted public-key verification and optional mandatory gate in release-stage and sandbox-execute
- [x] Explicit shared file/directory linking into staged releases (existing shared data only; no copy or delete)
- [x] HTTP health check and guarded automatic rollback primitive (CI passed on Python 3.11–3.13; no service restart)
- [ ] Service-aware health checks, readiness windows and failure-injection tests
- [x] Read-only systemd, Nginx, Apache and PHP-FPM binary/version capability probe (CI-tested; no service/config mutation)
- [x] Nginx static/proxy/PHP-FPM config renderer (review-only; no file writes or reload)
- [x] Nginx static/proxy generated-config parser integration test using `nginx -t` (CI; does not install or reload production config)
- [ ] Nginx install/validation/reload adapter behind capability checks
- [x] Hardened systemd service unit renderer (review-only; no unit writes, enable or restart)\n- [ ] systemd install/validation/reload adapter behind capability checks\n
## Phase 4 — data, domains and operations
- [x] PostgreSQL custom-format backup and read-only archive listing verification (no restore or migration)
- [ ] Database inventory and backup-first migration workflow
- [x] PostgreSQL restore into a new database only, explicit approval, no-overwrite semantics and disposable PostgreSQL 16 round-trip CI
- [ ] DNS and certificate adapters
- [x] Bounded filesystem backup and restore into a new destination (no DB backup yet)
- [ ] Database backup/migration workflow, monitoring and centralized audit history
- [ ] DirectAdmin adapter only where official interfaces are verified

## Phase 5 — release hardening
- [x] CI build of wheel/source distributions with Twine metadata validation and SHA-256 checksum artifact (no publishing or signing)\n- [ ] Integration tests on supported Ubuntu LTS versions
- [ ] Failure injection and rollback tests
- [x] Detached signed release artifacts and checksums (manual verification CLI; pipeline enforcement pending)
- [x] Initial isolated Ubuntu installation guide (production installer/upgrade workflow remains pending)

Roadmap checkboxes are not claims of production readiness. Each adapter needs an explicit tested support range.
