#!/usr/bin/env bash
# Build the release artifacts into dist/:
#   beepbox-studio-<ver>.tar.gz   beepbox-studio-<ver>.zip   beepbox-studio_<ver>_all.deb   SHA256SUMS
#
# Needs: python3, git, npm, dpkg-deb, zip, tar (plus internet the first time, to build the editors).
# Only boxes with "bundle": true in boxes.json are shipped.
set -euo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

VERSION="$(tr -d '[:space:]' < VERSION)"
NAME="beepbox-studio-$VERSION"
DIST="$ROOT/dist"
STAGE="$DIST/stage/$NAME"
DEB="$DIST/deb"

for tool in python3 tar zip dpkg-deb; do
    command -v "$tool" >/dev/null 2>&1 || { echo "Missing required command: $tool" >&2; exit 1; }
done

echo "==> Preparing environment, editors and UI modules"
[[ -x .venv/bin/python ]] || ./setup.sh
.venv/bin/python tools/build_boxes.py
./build_ui.sh

echo "==> Staging $NAME"
rm -rf "$DIST"
mkdir -p "$STAGE/app" "$STAGE/vendor"

# application code (generated *_rc.py / ui_mainwindow.py are included; no caches)
cp app/*.py app/*.js "$STAGE/app/"
cp -r web assets "$STAGE/"
cp boxes.json VERSION requirements.txt LICENSE README.md CHANGELOG.md THIRD_PARTY_NOTICES.md "$STAGE/"
cp -r vendor/_shared "$STAGE/vendor/"

# bundled boxes only: the built site plus the upstream license files
.venv/bin/python - "$STAGE" <<'PY'
import json, shutil, sys
from pathlib import Path

stage = Path(sys.argv[1])
manifest = json.loads(Path("boxes.json").read_text(encoding="utf-8"))
keep = []
skip = shutil.ignore_patterns(".git", "node_modules", "*.map", "__pycache__")
for box in manifest["boxes"]:
    if not box.get("bundle", True):
        print(f"  skipping {box['id']} (bundle: false)")
        continue
    src = Path(box["dir"])
    site = src / box.get("site", ".")
    if not (site / "index.html").is_file():
        sys.exit(f"{box['id']} is not built; run tools/build_boxes.py")
    dest = stage / box["dir"]
    shutil.copytree(site, dest / box.get("site", "."), ignore=skip, dirs_exist_ok=True)
    for lic in src.glob("LICENSE*"):
        shutil.copy2(lic, dest / lic.name)
    keep.append(box)
    print(f"  bundled {box['id']}")
manifest["boxes"] = keep
(stage / "boxes.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
PY

# normalise permissions
find "$STAGE" -type d -exec chmod 755 {} +
find "$STAGE" -type f -exec chmod 644 {} +

echo "==> tar.gz and zip"
ARCH="$DIST/stage-archive/$NAME"
mkdir -p "$ARCH"
cp -r "$STAGE/." "$ARCH/"
cp packaging/install.sh packaging/uninstall.sh "$ARCH/"
cp packaging/beepbox-studio.desktop "$ARCH/"
cp packaging/icon.png "$ARCH/beepbox-studio.png"
chmod 755 "$ARCH/install.sh" "$ARCH/uninstall.sh"
(cd "$DIST/stage-archive" && tar --owner=0 --group=0 --numeric-owner -czf "$DIST/$NAME.tar.gz" "$NAME")
(cd "$DIST/stage-archive" && zip -q -r -X "$DIST/$NAME.zip" "$NAME")

echo "==> .deb"
SHARE="$DEB/usr/share/beepbox-studio"
mkdir -p "$SHARE" "$DEB/DEBIAN" "$DEB/usr/bin" "$DEB/usr/share/applications" \
         "$DEB/usr/share/icons/hicolor/256x256/apps" "$DEB/usr/share/doc/beepbox-studio"
cp -r "$STAGE/." "$SHARE/"
# docs live under /usr/share/doc in a .deb
rm -f "$SHARE/LICENSE" "$SHARE/README.md" "$SHARE/CHANGELOG.md" "$SHARE/THIRD_PARTY_NOTICES.md" "$SHARE/requirements.txt"
install -m 755 packaging/launcher.sh "$DEB/usr/bin/beepbox-studio"
install -m 644 packaging/beepbox-studio.desktop "$DEB/usr/share/applications/beepbox-studio.desktop"
install -m 644 packaging/icon.png "$DEB/usr/share/icons/hicolor/256x256/apps/beepbox-studio.png"
install -m 644 README.md THIRD_PARTY_NOTICES.md "$DEB/usr/share/doc/beepbox-studio/"
install -m 644 packaging/debian/copyright "$DEB/usr/share/doc/beepbox-studio/copyright"
gzip -9n -c CHANGELOG.md > "$DEB/usr/share/doc/beepbox-studio/changelog.gz"
chmod 644 "$DEB/usr/share/doc/beepbox-studio/changelog.gz"

INSTALLED_KB="$(du -sk "$DEB/usr" | cut -f1)"
sed -e "s/@VERSION@/$VERSION/" -e "s/@SIZE@/$INSTALLED_KB/" packaging/debian/control > "$DEB/DEBIAN/control"
(cd "$DEB" && find usr -type f -print0 | sort -z | xargs -0 md5sum > DEBIAN/md5sums)
dpkg-deb --root-owner-group -Zxz --build "$DEB" "$DIST/beepbox-studio_${VERSION}_all.deb" >/dev/null

echo "==> Checksums"
(cd "$DIST" && sha256sum "$NAME.tar.gz" "$NAME.zip" "beepbox-studio_${VERSION}_all.deb" | tee SHA256SUMS)
rm -rf "$DIST/stage" "$DIST/stage-archive" "$DEB"
echo
echo "Done. Artifacts are in $DIST/"
