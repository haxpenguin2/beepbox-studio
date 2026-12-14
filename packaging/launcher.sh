#!/bin/sh
# Installed by the .deb as /usr/bin/beepbox-studio.
APP=/usr/share/beepbox-studio
PYTHONPATH="$APP${PYTHONPATH:+:$PYTHONPATH}"
export PYTHONPATH
exec python3 -m app.main "$@"
