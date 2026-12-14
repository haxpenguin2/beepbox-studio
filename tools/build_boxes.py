#!/usr/bin/env python3
"""Fetch, build and localize every box listed in boxes.json.

Needs git, npm and internet access, but only while running this script. Afterwards
the app runs fully offline. Safe to re-run: boxes that are already built are skipped.

    python tools/build_boxes.py                  # everything in boxes.json
    python tools/build_boxes.py jummbox          # just one
    python tools/build_boxes.py --rebuild        # force a rebuild
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SHARED = ROOT / "vendor" / "_shared"

# Libraries the mods normally pull from CDNs at runtime. We vendor them so the app
# works offline. (lamejs is also what powers MP3 export.)
NPM_ASSETS = {
    "jquery@3.4.1": {"dist/jquery.min.js": "jquery.min.js"},
    "select2@4.0.7": {"dist/js/select2.min.js": "select2.min.js",
                      "dist/css/select2.min.css": "select2.min.css"},
    "lamejs@1.2.0": {"lame.min.js": "lame.min.js"},
}

# (pattern for the CDN tag, replacement file name in vendor/_shared, tag kind)
CDN_TAGS = [
    (re.compile(r"<script[^>]*code\.jquery\.com/jquery-[^>]*>\s*</script>", re.I), "jquery.min.js", "script"),
    (re.compile(r"<link[^>]*select2[^>]*\.css[^>]*>", re.I), "select2.min.css", "link"),
    (re.compile(r"<script[^>]*select2[^>]*\.js[^>]*>\s*</script>", re.I), "select2.min.js", "script"),
]


def run(cmd, cwd=None, env=None):
    print("  $", " ".join(cmd), flush=True)
    subprocess.run(cmd, cwd=cwd, env=env, check=True)


def fetch_shared() -> None:
    wanted = [n for files in NPM_ASSETS.values() for n in files.values()]
    if all((SHARED / n).is_file() for n in wanted):
        return
    print("Fetching shared offline libraries (jQuery, select2, lamejs)...")
    SHARED.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        for spec, files in NPM_ASSETS.items():
            run(["npm", "pack", spec, "--silent"], cwd=tmp)
            archive = Path(tmp) / (spec.replace("@", "-") + ".tgz")
            with tarfile.open(archive) as tar:
                for inner, outname in files.items():
                    member = tar.extractfile(f"package/{inner}")
                    (SHARED / outname).write_bytes(member.read())


def localize(site: Path) -> bool:
    """Write studio_index.html: index.html with CDN scripts swapped for local copies.

    The libraries are copied into <site>/studio_deps/ so the page keeps working even if
    the folder is moved or symlinked (no ../ paths).
    """
    index = site / "index.html"
    html = index.read_text(encoding="utf-8-sig")
    deps = site / "studio_deps"
    changed = False
    for pattern, name, kind in CDN_TAGS:
        url = f"studio_deps/{name}"
        tag = f'<script src="{url}"></script>' if kind == "script" else f'<link href="{url}" rel="stylesheet" />'
        html, count = pattern.subn(tag, html)
        if count:
            deps.mkdir(exist_ok=True)
            shutil.copyfile(SHARED / name, deps / name)
            changed = True
    target = site / "studio_index.html"
    if changed:
        target.write_text(html, encoding="utf-8")
    elif target.exists():
        target.unlink()
    return changed


def build(box: dict, rebuild: bool) -> None:
    directory = ROOT / box["dir"]
    site = directory / box.get("site", ".")
    if not directory.exists():
        cmd = ["git", "clone", "--depth", "1"]
        if box.get("ref"):
            cmd += ["--branch", box["ref"]]
        run(cmd + [box["repo"], str(directory)])
    built = (site / "index.html").is_file() and (site / "beepbox_editor.min.js").is_file()
    if box.get("build") and (rebuild or not built):
        install = ["npm", "ci"] if (directory / "package-lock.json").is_file() else ["npm", "install"]
        try:
            run(install, cwd=directory)
        except subprocess.CalledProcessError:
            run(["npm", "install"], cwd=directory)
        try:
            run(["npm", "run", "build"], cwd=directory)
        except subprocess.CalledProcessError:
            # Some mods' older terser/source-map pair breaks on Node >= 18 because
            # it sees the built-in fetch() and tries to load a .wasm the browser way.
            # Retry with fetch hidden via a tiny preload script.
            print("  Retrying the build with Node's built-in fetch hidden...")
            with tempfile.TemporaryDirectory() as tmp:
                preload = Path(tmp) / "nofetch.js"
                preload.write_text("delete globalThis.fetch;\n", encoding="utf-8")
                env = dict(os.environ)
                env["NODE_OPTIONS"] = (env.get("NODE_OPTIONS", "") + f" --require {preload}").strip()
                run(["npm", "run", "build"], cwd=directory, env=env)
    if not (site / "index.html").is_file():
        raise RuntimeError(f"{site / 'index.html'} was not produced")
    localize(site)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("ids", nargs="*", help="box ids to build (default: all)")
    parser.add_argument("--rebuild", action="store_true", help="rebuild even if already built")
    args = parser.parse_args()

    for tool in ("git", "npm"):
        if not shutil.which(tool):
            print(f"Missing required command: {tool}", file=sys.stderr)
            return 1
    boxes = json.loads((ROOT / "boxes.json").read_text(encoding="utf-8"))["boxes"]
    if args.ids:
        boxes = [b for b in boxes if b["id"] in args.ids]
    fetch_shared()

    ok, failed = [], []
    for box in boxes:
        print(f"\n== {box['name']} ({box['id']})")
        try:
            build(box, args.rebuild)
            ok.append(box["name"])
        except (subprocess.CalledProcessError, RuntimeError, OSError) as exc:
            print(f"  FAILED: {exc}", file=sys.stderr)
            failed.append(box["name"])
    print("\nReady:  ", ", ".join(ok) or "none")
    if failed:
        print("Failed: ", ", ".join(failed), "(re-run to retry; the others are unaffected)")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
