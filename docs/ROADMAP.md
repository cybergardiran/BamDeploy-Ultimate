# Roadmap

## Phase 1 — safe foundation
- [x] Python package and CLI
- [x] Read-only project scanner
- [x] ZIP metadata safety inspector
- [x] JSON reports, tests and CI
- [ ] Expand fixtures and platform tests

## Phase 2 — analysis and TUI
- [x] Textual terminal UI
- [x] Runtime constraint inspection for Node.js, Python, PHP and Ruby metadata
- [ ] Lockfile and runtime-manager analysis
- [ ] Explicit detect / plan / deploy support matrix
- [ ] Human-readable deployment plan; no server mutation yet

## Phase 3 — controlled deployment engine
- [ ] Non-mutating deployment plan and target/release-ID validation (implementation committed; CI verification pending)
- [ ] Immutable releases and atomic current symlink
- [ ] Shared persistent storage handling
- [ ] Health checks and rollback
- [ ] systemd and web-server adapters behind capability checks

## Phase 4 — data, domains and operations
- [ ] Database inventory and backup-first migration workflow
- [ ] DNS and certificate adapters
- [ ] Backup/restore, monitoring and audit history
- [ ] DirectAdmin adapter only where official interfaces are verified

## Phase 5 — release hardening
- [ ] Integration tests on supported Ubuntu LTS versions
- [ ] Failure injection and rollback tests
- [ ] Signed release artifacts and checksums
- [ ] Installation and upgrade documentation

Roadmap checkboxes are not claims of production readiness. Each adapter needs an explicit tested support range.
