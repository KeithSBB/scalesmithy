#!/usr/bin/env bash
# Copy the Scale Smithy launcher and desktop entry into the user directories.
set -euo pipefail

VENV="${SCALESMITHY_VENV:-$HOME/.venvs/scalesmithy}"
if [[ ! -x "$VENV/bin/scalesmithy" ]]; then
  cat >&2 <<EOF
The Scale Smithy virtualenv is not built yet (no executable at $VENV/bin/scalesmithy).
Run ./scalesmithy.sh first (it builds the venv), then rerun ./install-desktop.sh.
EOF
  exit 1
fi

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BIN_DIR="$HOME/.local/bin"
DATA_HOME="${XDG_DATA_HOME:-$HOME/.local/share}"
APP_DIR="$DATA_HOME/applications"
ICON_DIR="$DATA_HOME/icons/hicolor/256x256/apps"

mkdir -p "$BIN_DIR" "$APP_DIR" "$ICON_DIR"
install -m 755 "$HERE/scalesmithy.sh" "$BIN_DIR/scalesmithy.sh"
cp "$HERE/scalesmithy_data/resources/corners.png" "$ICON_DIR/scalesmithy.png"
sed "s|^Exec=.*|Exec=$BIN_DIR/scalesmithy.sh|" "$HERE/scalesmithy.desktop" > "$APP_DIR/scalesmithy.desktop"
echo "Installed $APP_DIR/scalesmithy.desktop"
