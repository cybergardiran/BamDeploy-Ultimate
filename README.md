# BamDeploy Ultimate

Safety-first Linux project inspection and deployment automation. The project is delivered in verified phases; current features are inspection-only.

## Current milestone: 0.2.0 — analysis and terminal UI

- Read-only stack detection for common project manifests and framework dependencies.
- Declared runtime constraints from Node, Python, PHP and Ruby metadata.
- Interactive Textual terminal inspector.
- Non-extracting ZIP safety inspection.
- JSON reports, unit tests and GitHub Actions CI.

**Not implemented:** production deployment, privileged server changes, database migrations, DNS/TLS automation, rollback, backup/restore and DirectAdmin integration. Do not use this milestone to deploy production workloads.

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
bamdeploy scan /path/to/project
bamdeploy runtime /path/to/project
bamdeploy inspect-zip /path/to/archive.zip
bamdeploy plan /path/to/project /var/www/example.com --release-id build-001
bamdeploy release-init /var/www/example.com
bamdeploy release-activate /var/www/example.com build-001
bamdeploy release-rollback /var/www/example.com --expected-current build-002 --previous build-001
bamdeploy tui
```

Scanning reads metadata only. It does not execute project code, invoke package managers or install runtimes. ZIP inspection does not extract archive contents. Runtime constraints are reported as declarations, not verified installed versions.

See [Architecture](docs/ARCHITECTURE.md), [Security](docs/SECURITY.md), and [Roadmap](docs/ROADMAP.md).
