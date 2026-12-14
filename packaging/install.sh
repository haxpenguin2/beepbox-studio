#!/usr/bin/env bash
# BeepBox Studio installer for the .tar.gz / .zip release.
# Installs per-user by default (no root needed). Creates a private Python venv with PySide6.
#
#   ./install.sh                  install to ~/.local
#   ./install.sh --prefix /usr/local   (run with sudo) system-wide
#   ./install.sh --system-python  use the system's PySide6 instead of making a venv
set -euo pipefail
HERE="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
PREFIX="$HOME/.local"
USE_VENV=1
while (($#)); do
    case "$1" in
        --prefix) PREFIX="$2"; shift 2 ;;
        --system-python) USE_VENV=0; shift ;;
        -h|--help) sed -n '2,8p' "${BASH_SOURCE[0]}"; exit 0 ;;
        *) echo "Unknown option: $1" >&2; exit 2 ;;
    esac
done

command -v python3 >/dev/null 2>&1 || { echo "python3 is required." >&2; exit 1; }
APP="$PREFIX/share/beepbox-studio"
BIN="$PREFIX/bin"
rm -rf "$APP"
mkdir -p "$APP" "$BIN" "$PREFIX/share/applications" "$PREFIX/share/icons/hicolor/256x256/apps"

for item in app web assets vendor boxes.json VERSION LICENSE README.md THIRD_PARTY_NOTICES.md requirements.txt; do
    [[ -e "$HERE/$item" ]] && cp -r "$HERE/$item" "$APP/"
done

PYTHON=python3
if ((USE_VENV)); then
    echo "Creating a Python environment and installing PySide6 (needs internet once)..."
    python3 -m venv "$APP/.venv"
    "$APP/.venv/bin/python" -m pip install --quiet --upgrade pip
    "$APP/.venv/bin/python" -m pip install --quiet -r "$APP/requirements.txt"
    PYTHON="$APP/.venv/bin/python"
fi

cat > "$BIN/beepbox-studio" <<LAUNCH
#!/bin/sh
PYTHONPATH="$APP\${PYTHONPATH:+:\$PYTHONPATH}"
export PYTHONPATH
exec "$PYTHON" -m app.main "\$@"
LAUNCH
chmod +x "$BIN/beepbox-studio"

install -m 644 "$HERE/beepbox-studio.png" "$PREFIX/share/icons/hicolor/256x256/apps/beepbox-studio.png"
sed "s|^Exec=.*|Exec=$BIN/beepbox-studio|" "$HERE/beepbox-studio.desktop" > "$PREFIX/share/applications/beepbox-studio.desktop"
command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database "$PREFIX/share/applications" 2>/dev/null || true

echo
echo "Installed BeepBox Studio $(cat "$APP/VERSION") to $APP"
case ":$PATH:" in *":$BIN:"*) ;; *) echo "Note: $BIN is not on your PATH. Add it, or launch from your app menu." ;; esac
echo "Run: beepbox-studio"
