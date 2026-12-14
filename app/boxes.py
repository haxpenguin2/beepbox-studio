"""Registry of installed boxes (BeepBox and its mods), read from boxes.json."""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Box:
    id: str
    name: str
    description: str
    page: Path  # the local HTML file that hosts this box's editor


def load_boxes(project_root: Path) -> list[Box]:
    """Boxes listed in boxes.json whose built page exists on disk, in manifest order."""
    manifest = project_root / "boxes.json"
    try:
        entries = json.loads(manifest.read_text(encoding="utf-8")).get("boxes", [])
    except (OSError, ValueError):
        return []
    boxes: list[Box] = []
    for entry in entries:
        site = project_root / entry["dir"] / entry.get("site", ".")
        # tools/build_boxes.py writes studio_index.html when a box's stock page
        # depends on CDN scripts. Prefer it so everything loads offline.
        page = site / "studio_index.html"
        if not page.is_file():
            page = site / entry.get("entry", "index.html")
        if page.is_file():
            boxes.append(Box(entry["id"], entry.get("name", entry["id"]),
                             entry.get("description", ""), page.resolve()))
    return boxes
