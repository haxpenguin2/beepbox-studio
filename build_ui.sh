#!/usr/bin/env bash
# Compile the Qt Designer form and resource files into Python modules (app/*.py).
set -euo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"

tool() {  # find a PySide6 tool in the venv first, then on PATH
    if [[ -x ".venv/bin/$1" ]]; then echo ".venv/bin/$1"
    elif command -v "$1" >/dev/null 2>&1; then command -v "$1"
    else echo "$1 not found. Run ./setup.sh first." >&2; exit 1
    fi
}
RCC="$(tool pyside6-rcc)"
UIC="$(tool pyside6-uic)"

# foo.qrc -> app/foo_rc.py (paths inside a .qrc are relative to the repo root)
for qrc in *.qrc; do
    [[ -e "$qrc" ]] || continue
    "$RCC" "$qrc" -o "app/${qrc%.qrc}_rc.py"
done
# --from-imports makes the generated form do "from . import logo_rc"
"$UIC" --from-imports ui/mainwindow.ui -o app/ui_mainwindow.py
