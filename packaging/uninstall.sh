#!/usr/bin/env bash
# Remove a BeepBox Studio installed by install.sh. Your song library is NOT touched.
set -euo pipefail
PREFIX="${1:-$HOME/.local}"
rm -rf "$PREFIX/share/beepbox-studio"
rm -f "$PREFIX/bin/beepbox-studio" \
      "$PREFIX/share/applications/beepbox-studio.desktop" \
      "$PREFIX/share/icons/hicolor/256x256/apps/beepbox-studio.png"
echo "Removed BeepBox Studio from $PREFIX."
echo "Your songs are kept in ~/.local/share/AliceApps/BeepBoxStudio/ (delete it to remove them)."
