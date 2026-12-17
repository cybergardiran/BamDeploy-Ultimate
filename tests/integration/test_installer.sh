#!/usr/bin/env bash
set -Eeuo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd -P)"
TMP="$(mktemp -d)"
trap 'rm -rf -- "$TMP"' EXIT

# A conflicting symlink must be preserved, and rejection must happen before venv creation.
mkdir -p "$TMP/conflict-bin"
ln -s /bin/true "$TMP/conflict-bin/bamdeploy"
if bash "$ROOT/scripts/install.sh" --prefix "$TMP/should-not-exist" --bin-dir "$TMP/conflict-bin"; then
  echo "Installer unexpectedly replaced a conflicting symlink." >&2
  exit 1
fi
[[ "$(readlink -- "$TMP/conflict-bin/bamdeploy")" == "/bin/true" ]]
[[ ! -e "$TMP/should-not-exist/venv" ]]

# A fresh isolated install must expose a working CLI.
bash "$ROOT/scripts/install.sh" --prefix "$TMP/prefix" --bin-dir "$TMP/bin"
[[ -L "$TMP/bin/bamdeploy" ]]
[[ "$(readlink -f -- "$TMP/bin/bamdeploy")" == "$TMP/prefix/venv/bin/bamdeploy" ]]
"$TMP/bin/bamdeploy" --help >/dev/null

echo "Installer smoke test passed."
