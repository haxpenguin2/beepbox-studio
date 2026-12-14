#!/usr/bin/env bash
# Open the main window form in Qt Designer.
set -euo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"

if [[ -x .venv/bin/pyside6-designer ]]; then
    exec .venv/bin/pyside6-designer ui/mainwindow.ui
elif command -v pyside6-designer >/dev/null 2>&1; then
    exec pyside6-designer ui/mainwindow.ui
elif command -v designer >/dev/null 2>&1; then
    exec designer ui/mainwindow.ui
else
    cat >&2 <<'MSG'
Qt Designer was not found.
On Arch Linux, install it with:
    sudo pacman -S qt6-tools
Then run this script again.
MSG
    exit 1
fi
