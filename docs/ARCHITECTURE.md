# Architecture

## Implemented components

- `scanner.py`: read-only filesystem evidence collection and conservative stack identification.
- `runtime.py`: declared runtime constraints from project metadata; it does not assert installed runtime versions.
- `archive.py`: ZIP metadata validation and bounded extraction safeguards.
- `deployment.py`: non-mutating deployment plan and protected-target validation.
- `releases.py`: release/shared layout, inactive release staging, atomic current-symlink activation, guarded rollback and health-check-gated activation.
- `integrity.py`: source and per-file SHA-256 manifests with drift verification. The manifest is stored with the release and is not a trusted publisher signature.
- `shared.py`: explicit links to pre-existing shared paths; no implicit copy, move or deletion.
- `health.py`: bounded HTTP(S) health checks without redirect following.
- `capabilities.py`: read-only host presence/version probes for systemd, Nginx, Apache and PHP-FPM.
- `operations.py`: typed allowlisted operation manifests with deterministic IDs and approval policy; review-only.\n- `executor.py`: experimental sandbox-only executor for layout initialization, inactive archive staging and integrity verification; dry-run by default, with JSONL audit logging.
- `cli.py` and `tui.py`: command-line and Textual interfaces.

## Safety boundaries

The host doctor invokes only fixed version arguments using argument arrays, no shell, and a short timeout. It does not inspect or change web-server configuration, enable/disable/restart services, install packages, change firewall rules, or access databases.

Release staging does not execute project code or package-manager scripts. Activation changes only the release pointer after validating the staged release. The HTTP health-check primitive does not restart services and cannot establish full application readiness by itself.

## Planned architecture

1. **Inventory** — extend read-only host/project inventory and explicit support matrix.
2. **Analysis** — lockfile/runtime-manager analysis and confidence-scored detection.
3. **Plan** — declarative deployment plan with preconditions, backup requirements and impact summary.
4. **Executor** — typed operations, least-privilege helper, audit trail and approval gates.
5. **Adapters** — service-aware systemd, Nginx/Apache, DirectAdmin, database and certificate integrations.
6. **Operations** — backup/restore, monitoring, retention and signed release provenance.

The operation manifest records intended steps for review only. The experimental sandbox executor accepts only the initial layout/stage/verify subset, requires an existing sandbox root and an explicit apply flag, and never activates a release. It is not a production executor. Any future executor must never accept arbitrary shell text from project metadata. Operations must be typed, validated and allowlisted. DirectAdmin support must use verified official interfaces rather than inferred filesystem edits.
