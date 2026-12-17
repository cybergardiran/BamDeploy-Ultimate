# Support matrix

This matrix distinguishes metadata detection from operations actually implemented. Detection does not imply that BamDeploy can install, configure, build or run the stack.

| Platform / stack | Detection | Runtime metadata | Safe ZIP staging | Production service adapter |
|---|---:|---:|---:|---:|
| Static site | Partial | N/A | Yes | No |
| PHP / Laravel / WordPress / Symfony / CodeIgniter | Partial | PHP constraint from Composer | Yes | No |
| Node.js / Express / React / Next.js / Vue / Nuxt / Angular | Partial | Node/npm/pnpm/yarn declarations and common version files | Yes | No |
| Python / Django / Flask / FastAPI | Partial | Python constraint from pyproject and common version files | Yes | No |
| Ruby | Partial | Ruby version file | Yes | No |
| Docker / Compose | Metadata detection only | Not validated | ZIP only | No |
| Java / Go / Rust | Manifest detection may be partial | Runtime-manager file discovery only | ZIP only | No |

## Host platforms

| Host | CI coverage | Notes |
|---|---|---|
| Ubuntu 22.04 | Python 3.11–3.13 | GitHub-hosted CI only |
| Ubuntu 24.04 | Python 3.11–3.13 | GitHub-hosted CI only |
| Other Linux distributions | Not tested | No compatibility claim |
| DirectAdmin | Not tested | No adapter implemented |

## Implemented operational primitives

- Project scan and declared-runtime inspection: read-only.
- ZIP inspection and bounded extraction: staging only; no project code execution.
- Release layout, atomic current-pointer switch, SHA-256 verification and explicit shared-path linking.
- Detached Ed25519 artifact signing and verification; the public key must be trusted out-of-band.
- HTTP health-gated activation with a verified previous release and automatic rollback on failed readiness.
- Nginx static/proxy/PHP-FPM config rendering plus guarded root-only apply, `nginx -t`, backup and reload path.
- systemd unit rendering plus guarded root-only apply, `systemd-analyze verify`, service start/restart and rollback attempts.
- systemd-coordinated release activation with service readiness polling and separate release/service rollback reporting. Automated tests cover success and injected failure paths; real VPS validation remains pending.
- PostgreSQL custom-format backup/restore and backup-first SQL migration; restore is restricted to a new database with explicit approval.
- Read-only TLS endpoint inspection: platform trust-store and hostname verification, SAN/issuer/expiry reporting; does not issue or renew certificates.
- Local isolated checkout installer/updater and CI smoke test; it does not provision OS packages or host services.
- Host doctor: binary/version presence only; it does not validate full server configuration or application health.

## Not supported for production automation yet

- Framework-specific build/dependency installation recipes and application-specific runtime orchestration.
- Apache virtual-host management and PHP-FPM pool lifecycle management.
- DNS automation, ACME/Let's Encrypt issuance and renewal orchestration (TLS inspection is available, but not issuance/renewal).
- DirectAdmin integration.
- Complete multi-site inventory, orchestration, per-site policy and centralized audit retention/monitoring.
- Unattended production host provisioning and signed release publication/update pipeline.
- Full end-to-end disposable VPS acceptance, failure injection and restore drills.

A stack must not be described as production-deployable until its adapter has integration tests on the declared host range, backup/restore coverage, rollback tests and documented privilege boundaries.
