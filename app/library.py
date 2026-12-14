from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class Song:
    id: int
    title: str
    song_hash: str
    created_at: str
    updated_at: str
    box: str = "beepbox"


class LibraryStore:
    """Small, local-only SQLite library for BeepBox song hashes."""

    FORMAT_NAME = "beepbox-studio-song"
    FORMAT_VERSION = 1
    DEFAULT_BOX = "beepbox"

    def __init__(self, database_path: Path) -> None:
        self.database_path = database_path
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        self.connection = sqlite3.connect(self.database_path)
        self.connection.row_factory = sqlite3.Row
        self.connection.execute("PRAGMA foreign_keys = ON")
        self.connection.execute("PRAGMA journal_mode = WAL")
        self._initialize()

    def _initialize(self) -> None:
        self.connection.execute(
            """
            CREATE TABLE IF NOT EXISTS songs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                song_hash TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
                updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
            )
            """
        )
        # Migration: libraries made before multi-box support have no `box`
        # column. Every existing song was made in BeepBox, so that's the default.
        columns = {row["name"] for row in self.connection.execute("PRAGMA table_info(songs)")}
        if "box" not in columns:
            self.connection.execute(
                "ALTER TABLE songs ADD COLUMN box TEXT NOT NULL DEFAULT 'beepbox'"
            )
        self.connection.execute(
            "CREATE INDEX IF NOT EXISTS songs_updated_idx ON songs(updated_at DESC)"
        )
        self.connection.commit()

    def close(self) -> None:
        self.connection.close()

    def create_song(self, title: str, song_hash: str = "", box: str | None = None) -> Song:
        clean_title = title.strip() or "Untitled Song"
        cursor = self.connection.execute(
            "INSERT INTO songs(title, song_hash, box) VALUES (?, ?, ?)",
            (clean_title, song_hash.lstrip("#"), box or self.DEFAULT_BOX),
        )
        self.connection.commit()
        return self.get_song(int(cursor.lastrowid))

    def get_song(self, song_id: int) -> Song:
        row = self.connection.execute(
            "SELECT id, title, song_hash, created_at, updated_at, box FROM songs WHERE id = ?",
            (song_id,),
        ).fetchone()
        if row is None:
            raise KeyError(f"Song {song_id} does not exist")
        return Song(**dict(row))

    def list_songs(self, search: str = "") -> list[Song]:
        query = search.strip()
        if query:
            rows = self.connection.execute(
                """SELECT id, title, song_hash, created_at, updated_at, box
                   FROM songs WHERE title LIKE ? ESCAPE '\\'
                   ORDER BY updated_at DESC, id DESC""",
                (f"%{self._escape_like(query)}%",),
            ).fetchall()
        else:
            rows = self.connection.execute(
                """SELECT id, title, song_hash, created_at, updated_at, box
                   FROM songs ORDER BY updated_at DESC, id DESC"""
            ).fetchall()
        return [Song(**dict(row)) for row in rows]

    @staticmethod
    def _escape_like(value: str) -> str:
        return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")

    def update_song_hash(self, song_id: int, song_hash: str) -> bool:
        normalized = song_hash.lstrip("#")
        current = self.connection.execute(
            "SELECT song_hash FROM songs WHERE id = ?", (song_id,)
        ).fetchone()
        if current is None:
            raise KeyError(f"Song {song_id} does not exist")
        if current["song_hash"] == normalized:
            return False
        self.connection.execute(
            """UPDATE songs SET song_hash = ?,
               updated_at = strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE id = ?""",
            (normalized, song_id),
        )
        self.connection.commit()
        return True

    def rename_song(self, song_id: int, title: str) -> None:
        clean_title = title.strip()
        if not clean_title:
            raise ValueError("A song title cannot be empty")
        self.connection.execute(
            """UPDATE songs SET title = ?,
               updated_at = strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE id = ?""",
            (clean_title, song_id),
        )
        self.connection.commit()

    def duplicate_song(self, song_id: int, title: str | None = None) -> Song:
        original = self.get_song(song_id)
        new_title = title or f"{original.title} (copy)"
        return self.create_song(new_title, original.song_hash, original.box)

    def delete_song(self, song_id: int) -> None:
        self.connection.execute("DELETE FROM songs WHERE id = ?", (song_id,))
        self.connection.commit()

    def export_song(self, song_id: int, destination: Path) -> None:
        song = self.get_song(song_id)
        payload: dict[str, Any] = {
            "format": self.FORMAT_NAME,
            "version": self.FORMAT_VERSION,
            "title": song.title,
            "box": song.box,
            "song_hash": song.song_hash,
        }
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")

    def import_song(self, source: Path) -> Song:
        try:
            payload = json.loads(source.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            raise ValueError(f"Could not read song file: {exc}") from exc
        if not isinstance(payload, dict) or payload.get("format") != self.FORMAT_NAME:
            raise ValueError("This is not a BeepBox Studio song file (.bbsong).")
        if payload.get("version") != self.FORMAT_VERSION:
            raise ValueError("This song file was made by an unsupported BeepBox Studio version.")
        title = payload.get("title", "Imported Song")
        song_hash = payload.get("song_hash", "")
        box = payload.get("box", self.DEFAULT_BOX)  # files from older versions have no box
        if not isinstance(title, str) or not isinstance(song_hash, str) or not isinstance(box, str):
            raise ValueError("The song file contains invalid title or song data.")
        return self.create_song(title, song_hash, box)
