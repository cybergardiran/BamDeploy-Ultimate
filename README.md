# BamDeploy Ultimate

Safety-first Linux project inspection and deployment automation. This repository is being developed in verified phases.

## Current milestone: 0.1.0 foundation

- Read-only project stack detection.
- Non-extracting ZIP safety inspection.
- JSON reports.
- Unit tests and GitHub Actions CI.

**Not implemented yet:** deployment, privileged server changes, database migrations, DNS/TLS automation, rollback, backup/restore and DirectAdmin integration. Do not use this milestone to deploy production workloads.

## Requirements

Python 3.11+. No API key, GitHub password, server credential or external service is needed for scanning.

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
bamdeploy inspect-zip /path/to/archive.zip
```

Scanning is read-only. ZIP inspection never extracts or executes archive contents. Unknown projects fail closed and require manual review.

See [Architecture](docs/ARCHITECTURE.md), [Security](docs/SECURITY.md), and [Roadmap](docs/ROADMAP.md).
