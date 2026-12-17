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
- Release layout and atomic current-pointer switch: implemented with unit tests.
- SHA-256 manifest verification: detects drift, but does not authenticate publisher identity.
- Explicit shared path linking: only pre-existing paths; no implicit copy or deletion.
- HTTP health-gated activation: requires an existing rollback target; does not restart services.
- Host doctor: binary/version presence only; does not validate config syntax or service health.

## Not supported for production automation yet

- Build/install commands and framework-specific deployment recipes.
- systemd unit creation/restart/enablement.
- Nginx/Apache virtual-host generation, validation or reload.
- PHP-FPM pool management and readiness checks.
- Database discovery, backup, restore and migration orchestration.
- DNS, ACME/TLS and DirectAdmin operations.
- Multi-site orchestration, audit retention and monitoring.
- Trusted artifact signatures and immutable release enforcement.
- Full end-to-end VPS acceptance testing.

A stack must not be described as production-deployable until its adapter has integration tests on the declared host range, backup/restore coverage, rollback tests and documented privilege boundaries.
