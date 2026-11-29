#!/usr/bin/env bash
# Start Scale Smithy from a virtualenv, creating and installing it if needed.
set -euo pipefail

VENV="${SCALESMITHY_VENV:-$HOME/.venvs/scalesmithy}"

if [[ ! -x "$VENV/bin/scalesmithy" ]]; then
  python3 -m venv "$VENV"
  "$VENV/bin/pip" install --upgrade pip
  HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
  if [[ -f "$HERE/setup.py" ]]; then
    "$VENV/bin/pip" install "$HERE"
  else
    "$VENV/bin/pip" install "git+https://github.com/KeithSBB/scalesmithy"
  fi
fi

exec "$VENV/bin/scalesmithy" "$@"
