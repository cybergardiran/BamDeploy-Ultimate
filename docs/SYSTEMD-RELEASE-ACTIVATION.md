# systemd-coordinated release activation

`bamdeploy release-systemd-activate` coordinates a verified release switch with one
explicit systemd service and an HTTP readiness window.

## Safety model

- Dry-run is the default.
- Applying requires root, `--apply`, and `--approve-mutations`.
- The candidate and currently active release must both pass their SHA-256 integrity
  manifests before any mutation.
- A valid previous active release is mandatory as the rollback target.
- Only a simple explicitly named `.service` unit is accepted.
- BamDeploy switches the managed `current` symlink, starts/restarts the unit, and
  polls systemd state plus the HTTP endpoint until healthy or the readiness window ends.
- If start or readiness fails, it attempts to restore the prior symlink and prior
  service state. Release and service rollback outcomes are reported separately.
- The adapter does not install/edit unit files, alter Nginx, execute project scripts,
  change databases, or install packages.

## Dry-run

```bash
bamdeploy release-systemd-activate /var/www/example.test build-2026-12-17 \
  --unit example-app.service --health-url https://example.test/health
```

## Explicit apply

Review the dry-run output and verify the site root, release ID, unit, and health URL.
Then, only during an approved maintenance window:

```bash
sudo bamdeploy release-systemd-activate /var/www/example.test build-2026-12-17 \
  --unit example-app.service --health-url https://example.test/health \
  --apply --approve-mutations
```

This feature has automated tests but still requires validation on a disposable Ubuntu
host with a real systemd service before it is recommended for production use.
