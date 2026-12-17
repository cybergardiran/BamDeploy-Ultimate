#!/usr/bin/env bash
# Install or upgrade BamDeploy from this checkout into an isolated virtualenv.
# No apt, system service, web-server, database, or production-site changes are made.
set -Eeuo pipefail

PREFIX="${BAMDEPLOY_PREFIX:-${HOME}/.local/share/bamdeploy-ultimate}"
BIN_DIR="${BAMDEPLOY_BIN_DIR:-${HOME}/.local/bin}"
PYTHON="${PYTHON:-python3}"
FORCE_LINK=0

usage() {
  cat <<'EOF'
Usage: scripts/install.sh [--prefix PATH] [--bin-dir PATH] [--python COMMAND] [--force-link]

Installs/upgrades the current checkout into PREFIX/venv and exposes the CLI
as BIN_DIR/bamdeploy. It never uses sudo or changes system services/configs.
EOF
}

while (($#)); do
  case "$1" in
    --prefix) [[ $# -ge 2 ]] || { usage >&2; exit 2; }; PREFIX="$2"; shift 2 ;;
    --bin-dir) [[ $# -ge 2 ]] || { usage >&2; exit 2; }; BIN_DIR="$2"; shift 2 ;;
    --python) [[ $# -ge 2 ]] || { usage >&2; exit 2; }; PYTHON="$2"; shift 2 ;;
    --force-link) FORCE_LINK=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) printf 'Unknown option: %s\n' "$1" >&2; usage >&2; exit 2 ;;
  esac
done

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
REPO_ROOT="$(cd -- "${SCRIPT_DIR}/.." && pwd -P)"
[[ -f "${REPO_ROOT}/pyproject.toml" ]] || { echo "pyproject.toml not found; run from a valid checkout." >&2; exit 1; }
command -v "$PYTHON" >/dev/null 2>&1 || { echo "Python executable not found: $PYTHON" >&2; exit 1; }

PY_VERSION="$("$PYTHON" -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')"
"$PYTHON" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)' || {
  echo "Python 3.11 or newer is required (found $PY_VERSION)." >&2; exit 1;
}

mkdir -p -- "$PREFIX" "$BIN_DIR"
PREFIX="$(cd -- "$PREFIX" && pwd -P)"
BIN_DIR="$(cd -- "$BIN_DIR" && pwd -P)"
VENV="${PREFIX}/venv"
CLI="${VENV}/bin/bamdeploy"
LINK="${BIN_DIR}/bamdeploy"

# Refuse to replace an unrelated command or symlink before creating/upgrading the venv.
if [[ -e "$LINK" || -L "$LINK" ]]; then
  if [[ -L "$LINK" ]]; then
    EXISTING_LINK="$(readlink -- "$LINK")"
    if [[ "$EXISTING_LINK" != "$CLI" ]] && (( FORCE_LINK == 0 )); then
      echo "Refusing to replace existing symlink: $LINK -> $EXISTING_LINK (use --force-link after review)." >&2
      exit 1
    fi
  elif (( FORCE_LINK == 0 )); then
    echo "Refusing to overwrite existing non-symlink: $LINK (use --force-link after review)." >&2
    exit 1
  fi
fi

if [[ -L "$VENV" ]]; then
  echo "Refusing virtualenv symlink: $VENV" >&2; exit 1
fi
if [[ ! -x "${VENV}/bin/python" ]]; then
  "$PYTHON" -m venv "$VENV"
fi

"${VENV}/bin/python" -m pip install --upgrade pip
"${VENV}/bin/python" -m pip install --upgrade "$REPO_ROOT"
[[ -x "$CLI" ]] || { echo "Installation completed but CLI entry point is missing." >&2; exit 1; }

ln -sfn -- "$CLI" "$LINK"

printf 'BamDeploy installed/updated successfully.\n'
printf 'Virtualenv: %s\n' "$VENV"
printf 'Command:    %s\n' "$LINK"
printf 'Version:    '
"$CLI" --help >/dev/null
"${VENV}/bin/python" -c 'from importlib.metadata import version; print(version("bamdeploy-ultimate"))'
printf 'Ensure %s is in PATH.\n' "$BIN_DIR"
