#!/usr/bin/env bash
# Start Scale Smithy from a virtualenv, creating and installing it if needed.
set -euo pipefail

VENV="${SCALESMITHY_VENV:-$HOME/.venvs/scalesmithy}"

if [[ ! -x "$VENV/bin/scalesmithy" ]]; then
  python3 -m venv "$VENV"
  # python-rtmidi has no wheel on some Pythons and then builds against ALSA.
  if ! "$VENV/bin/python" -c "import rtmidi" >/dev/null 2>&1; then
    if ! { command -v pkg-config >/dev/null 2>&1 && pkg-config --exists alsa \
        && { command -v g++ >/dev/null 2>&1 || command -v c++ >/dev/null 2>&1; }; }; then
      cat >&2 <<'EOF'
python-rtmidi is not installed in this virtualenv and must be built from source.
That build needs the ALSA development files and a C++ compiler.

Fedora:  sudo dnf install alsa-lib-devel gcc-c++ python3-devel
Debian:  sudo apt install libasound2-dev g++ python3-dev
EOF
      exit 1
    fi
  fi
  "$VENV/bin/pip" install --upgrade pip
  HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
  if [[ -f "$HERE/setup.py" ]]; then
    "$VENV/bin/pip" install "$HERE"
  else
    "$VENV/bin/pip" install "git+https://github.com/KeithSBB/scalesmithy"
  fi
fi

exec "$VENV/bin/scalesmithy" "$@"
