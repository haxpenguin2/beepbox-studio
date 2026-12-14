#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"

missing=()
for command in python3 git npm; do
    command -v "$command" >/dev/null 2>&1 || missing+=("$command")
done
if ((${#missing[@]})); then
    printf 'Missing required commands: %s\n' "${missing[*]}" >&2
    printf 'On Arch Linux, install them with: sudo pacman -S python git nodejs npm\n' >&2
    exit 1
fi

if [[ ! -d .venv ]]; then
    python3 -m venv .venv
fi
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -r requirements.txt

echo 'Fetching and building the editors listed in boxes.json (the first run takes a few minutes)...'
.venv/bin/python tools/build_boxes.py

./build_ui.sh
printf '\nSetup complete.\n'
printf 'Run the app with: ./run.sh\n'
printf 'Open the UI in Qt Designer with: ./designer.sh\n'
printf 'Runtime networking is blocked inside the app; the editors are served locally.\nTo add or repair a box later: .venv/bin/python tools/build_boxes.py [boxid] [--rebuild]\n'
