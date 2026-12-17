# Architecture

## Implemented foundation

- `scanner.py`: read-only filesystem evidence collection and conservative stack identification.
- `archive.py`: ZIP metadata inspection and rejection of unsafe archive properties. It does not extract.
- `cli.py`: argument parsing and JSON reporting only.

The CLI does not invoke package managers, shell commands, service managers, database clients or web-server tools.

## Planned architecture

1. Inventory — read-only host and project capability inventory.
2. Analysis — manifests, lockfiles, runtime constraints and confidence-scored detection.
3. Plan — declarative deployment plan with preconditions and impact summary.
4. Executor — narrow operation adapters, privilege separation, audit trail and rollback hooks.
5. Adapters — systemd, Nginx/Apache, DirectAdmin, database and certificate integrations.

The executor must never accept arbitrary shell text from project metadata. Operations must be typed, validated and allowlisted.
