#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"
if [[ ! -x .venv/bin/python ]]; then
    echo 'The Python environment is missing. Run ./setup.sh first.' >&2
    exit 1
fi
./build_ui.sh
exec .venv/bin/python -m app.main "$@"
