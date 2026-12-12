from __future__ import annotations

import json
import sqlite3
import threading
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .config import ensure_dir
from .logging_config import get_logger
from .models import Track

logger = get_logger("library")
HISTORY_CAP = 200


@dataclass(frozen=True, slots=True)
class PlaylistSummary:
    id: str
    name: str
    description: str
    cover_url: str | None
    source_platform: str
    source_url: str | None
    pinned: bool
    auto_sync: bool
    created_at: float
    updated_at: float
    last_synced_at: float | None
    track_count: int = 0
    total_duration: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "description": self.description,
            "cover_url": self.cover_url,
            "source_platform": self.source_platform,
            "source_url": self.source_url,
            "pinned": self.pinned,
            "auto_sync": self.auto_sync,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "last_synced_at": self.last_synced_at,
            "track_count": self.track_count,
            "total_duration": self.total_duration,
        }


class MusicLibrary:
    """SQLite-backed store for favorites, playlists, play history, settings, and match resolution cache."""

    def __init__(self, db_path: Path) -> None:
        db_path = Path(db_path)
        ensure_dir(db_path.parent)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON")
        try:
            self._conn.execute("PRAGMA journal_mode = WAL")
            self._conn.execute("PRAGMA busy_timeout = 5000")
            self._conn.execute("PRAGMA synchronous = NORMAL")
        except sqlite3.Error as exc:
            logger.warning("Could not set performance pragmas on %s: %s", db_path, exc)
        self._init_schema()
        with self._lock:
            self._cached_favorite_ids: set[str] = {
                row["track_id"] for row in self._conn.execute("SELECT track_id FROM favorites")
            }
            self._cached_settings: dict[str, str] = {}
            for row in self._conn.execute("SELECT key, value FROM kv"):
                if row["value"] is not None:
                    self._cached_settings[row["key"]] = str(row["value"])

    def _init_schema(self) -> None:
        with self._lock:
            self._conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS tracks (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    artist TEXT NOT NULL DEFAULT '',
                    duration INTEGER,
                    source TEXT NOT NULL DEFAULT '',
                    webpage_url TEXT NOT NULL UNIQUE,
                    thumbnail_url TEXT,
                    album TEXT,
                    play_count INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS favorites (
                    track_id TEXT PRIMARY KEY REFERENCES tracks(id) ON DELETE CASCADE,
                    added_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS play_history (
                    entry_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    track_id TEXT NOT NULL REFERENCES tracks(id) ON DELETE CASCADE,
                    played_at REAL NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_history_played ON play_history(played_at DESC);
                CREATE TABLE IF NOT EXISTS kv (
                    key TEXT PRIMARY KEY,
                    value TEXT
                );
                CREATE TABLE IF NOT EXISTS playlists (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    description TEXT NOT NULL DEFAULT '',
                    cover_url TEXT,
                    source_platform TEXT NOT NULL DEFAULT 'local',
                    source_url TEXT,
                    pinned INTEGER NOT NULL DEFAULT 0,
                    auto_sync INTEGER NOT NULL DEFAULT 0,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL,
                    last_synced_at REAL
                );
                CREATE TABLE IF NOT EXISTS playlist_tracks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    playlist_id TEXT NOT NULL REFERENCES playlists(id) ON DELETE CASCADE,
                    track_id TEXT NOT NULL REFERENCES tracks(id) ON DELETE CASCADE,
                    position INTEGER NOT NULL,
                    added_at REAL NOT NULL,
                    source_meta_json TEXT
                );
                CREATE INDEX IF NOT EXISTS idx_playlist_tracks_pid ON playlist_tracks(playlist_id, position);
                CREATE TABLE IF NOT EXISTS resolved_sources (
                    source_key TEXT PRIMARY KEY,
                    track_id TEXT NOT NULL,
                    webpage_url TEXT NOT NULL,
                    source TEXT NOT NULL,
                    title TEXT NOT NULL,
                    artist TEXT NOT NULL,
                    duration INTEGER,
                    thumbnail_url TEXT,
                    confidence REAL NOT NULL DEFAULT 1.0,
                    updated_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS local_folders (
                    path TEXT PRIMARY KEY,
                    enabled INTEGER NOT NULL DEFAULT 1,
                    last_scanned_at REAL
                );
                CREATE TABLE IF NOT EXISTS eq_presets (
                    name TEXT PRIMARY KEY,
                    gains_json TEXT NOT NULL,
                    updated_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS downloaded_tracks (
                    track_key TEXT PRIMARY KEY,
                    file_path TEXT NOT NULL,
                    downloaded_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS local_tracks (
                    id TEXT PRIMARY KEY,
                    path TEXT NOT NULL UNIQUE,
                    title TEXT NOT NULL,
                    artist TEXT NOT NULL DEFAULT '',
                    album TEXT,
                    duration INTEGER,
                    mtime REAL NOT NULL DEFAULT 0,
                    size INTEGER NOT NULL DEFAULT 0
                );
                """
            )
            # Additive column migrations for pre-v1.0 databases
            existing_cols = {
                row["name"] for row in self._conn.execute("PRAGMA table_info(tracks)").fetchall()
            }
            if "thumbnail_url" not in existing_cols:
                self._conn.execute("ALTER TABLE tracks ADD COLUMN thumbnail_url TEXT")
            if "album" not in existing_cols:
                self._conn.execute("ALTER TABLE tracks ADD COLUMN album TEXT")
            if "play_count" not in existing_cols:
                self._conn.execute("ALTER TABLE tracks ADD COLUMN play_count INTEGER NOT NULL DEFAULT 0")
            self._conn.commit()

    def upsert_track(self, track: Track) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT INTO tracks (id, title, artist, duration, source, webpage_url, thumbnail_url, album) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(id) DO UPDATE SET "
                "title=excluded.title, artist=excluded.artist, duration=COALESCE(excluded.duration, tracks.duration), "
                "thumbnail_url=COALESCE(excluded.thumbnail_url, tracks.thumbnail_url), "
                "album=COALESCE(excluded.album, tracks.album)",
                (
                    track.id,
                    track.title,
                    track.artist,
                    track.duration,
                    track.source,
                    track.webpage_url,
                    track.thumbnail_url,
                    track.album,
                ),
            )

    def set_favorite(self, track: Track, favorite: bool) -> None:
        with self._lock:
            if favorite:
                self._cached_favorite_ids.add(track.id)
                self.upsert_track(track)
                with self._conn:
                    self._conn.execute(
                        "INSERT OR IGNORE INTO favorites (track_id, added_at) VALUES (?, ?)",
                        (track.id, time.time()),
                    )
            else:
                self._cached_favorite_ids.discard(track.id)
                with self._conn:
                    self._conn.execute("DELETE FROM favorites WHERE track_id = ?", (track.id,))

    def is_favorite(self, track_id: str) -> bool:
        with self._lock:
            return track_id in self._cached_favorite_ids

    def favorite_ids(self) -> set[str]:
        with self._lock:
            return set(self._cached_favorite_ids)

    def _tracks_from_rows(self, rows) -> list[Track]:
        keys = set(rows[0].keys()) if rows else set()
        return [
            Track(
                id=row["id"],
                title=row["title"],
                artist=row["artist"],
                duration=row["duration"],
                source=row["source"],
                webpage_url=row["webpage_url"],
                thumbnail_url=row["thumbnail_url"] if "thumbnail_url" in keys else None,
                album=row["album"] if "album" in keys else None,
            )
            for row in rows
        ]

    def favorites(self) -> list[Track]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT t.* FROM favorites f JOIN tracks t ON t.id = f.track_id ORDER BY f.added_at DESC"
            ).fetchall()
            return self._tracks_from_rows(rows)

    def record_play(self, track: Track) -> None:
        with self._lock:
            self.upsert_track(track)
            with self._conn:
                self._conn.execute(
                    "UPDATE tracks SET play_count = COALESCE(play_count, 0) + 1 WHERE id = ?",
                    (track.id,),
                )
                self._conn.execute(
                    "INSERT INTO play_history (track_id, played_at) VALUES (?, ?)", (track.id, time.time())
                )
                self._conn.execute(
                    "DELETE FROM play_history WHERE entry_id NOT IN ("
                    "SELECT entry_id FROM play_history ORDER BY played_at DESC, entry_id DESC LIMIT ?)",
                    (HISTORY_CAP,),
                )

    def recent_plays(self, limit: int = 50) -> list[Track]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT t.* FROM tracks t "
                "JOIN ("
                "    SELECT track_id, MAX(played_at) AS latest_play, MAX(entry_id) AS latest_entry "
                "    FROM play_history "
                "    GROUP BY track_id"
                ") h ON t.id = h.track_id "
                "ORDER BY h.latest_play DESC, h.latest_entry DESC LIMIT ?",
                (limit,),
            ).fetchall()
            return self._tracks_from_rows(rows)

    def most_played(self, limit: int = 50) -> list[Track]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM tracks WHERE play_count > 0 ORDER BY play_count DESC, title ASC LIMIT ?",
                (limit,),
            ).fetchall()
            return self._tracks_from_rows(rows)

    # ---------------- Playlists ----------------

    def _playlist_from_row(self, row: sqlite3.Row) -> PlaylistSummary:
        return PlaylistSummary(
            id=row["id"],
            name=row["name"],
            description=row["description"] or "",
            cover_url=row["cover_url"],
            source_platform=row["source_platform"] or "local",
            source_url=row["source_url"],
            pinned=bool(row["pinned"]),
            auto_sync=bool(row["auto_sync"]),
            created_at=float(row["created_at"]),
            updated_at=float(row["updated_at"]),
            last_synced_at=float(row["last_synced_at"]) if row["last_synced_at"] is not None else None,
            track_count=int(row["track_count"] or 0),
            total_duration=int(row["total_duration"] or 0),
        )

    def list_playlists(self) -> list[PlaylistSummary]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT p.*,
                       COUNT(pt.id) AS track_count,
                       COALESCE(SUM(COALESCE(t.duration, 0)), 0) AS total_duration
                FROM playlists p
                LEFT JOIN playlist_tracks pt ON pt.playlist_id = p.id
                LEFT JOIN tracks t ON t.id = pt.track_id
                GROUP BY p.id
                ORDER BY p.pinned DESC, p.updated_at DESC
                """
            ).fetchall()
            return [self._playlist_from_row(row) for row in rows]

    def get_playlist(self, playlist_id: str) -> PlaylistSummary | None:
        with self._lock:
            row = self._conn.execute(
                """
                SELECT p.*,
                       COUNT(pt.id) AS track_count,
                       COALESCE(SUM(COALESCE(t.duration, 0)), 0) AS total_duration
                FROM playlists p
                LEFT JOIN playlist_tracks pt ON pt.playlist_id = p.id
                LEFT JOIN tracks t ON t.id = pt.track_id
                WHERE p.id = ?
                GROUP BY p.id
                """,
                (playlist_id,),
            ).fetchone()
            return self._playlist_from_row(row) if row else None

    def find_playlist_by_source_url(self, source_url: str) -> PlaylistSummary | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT id FROM playlists WHERE source_url = ? LIMIT 1",
                (source_url,),
            ).fetchone()
            return self.get_playlist(row["id"]) if row else None

    def create_playlist(
        self,
        name: str,
        description: str = "",
        cover_url: str | None = None,
        source_platform: str = "local",
        source_url: str | None = None,
        pinned: bool = False,
        auto_sync: bool = False,
        playlist_id: str | None = None,
    ) -> PlaylistSummary:
        pid = playlist_id or f"pl_{uuid.uuid4().hex[:12]}"
        now = time.time()
        with self._lock, self._conn:
            self._conn.execute(
                """
                INSERT INTO playlists (
                    id, name, description, cover_url, source_platform, source_url,
                    pinned, auto_sync, created_at, updated_at, last_synced_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    pid,
                    name.strip() or "Untitled Playlist",
                    description or "",
                    cover_url,
                    source_platform or "local",
                    source_url,
                    1 if pinned else 0,
                    1 if auto_sync else 0,
                    now,
                    now,
                    now if source_url else None,
                ),
            )
        return self.get_playlist(pid)  # type: ignore[return-value]

    def update_playlist(
        self,
        playlist_id: str,
        *,
        name: str | None = None,
        description: str | None = None,
        cover_url: str | None = None,
        pinned: bool | None = None,
        auto_sync: bool | None = None,
        last_synced_at: float | None = None,
    ) -> PlaylistSummary | None:
        updates: list[str] = ["updated_at = ?"]
        params: list[Any] = [time.time()]
        if name is not None:
            updates.append("name = ?")
            params.append(name.strip() or "Untitled Playlist")
        if description is not None:
            updates.append("description = ?")
            params.append(description)
        if cover_url is not None:
            updates.append("cover_url = ?")
            params.append(cover_url or None)
        if pinned is not None:
            updates.append("pinned = ?")
            params.append(1 if pinned else 0)
        if auto_sync is not None:
            updates.append("auto_sync = ?")
            params.append(1 if auto_sync else 0)
        if last_synced_at is not None:
            updates.append("last_synced_at = ?")
            params.append(last_synced_at)

        params.append(playlist_id)
        with self._lock, self._conn:
            cur = self._conn.execute(
                f"UPDATE playlists SET {', '.join(updates)} WHERE id = ?",
                tuple(params),
            )
            if cur.rowcount == 0:
                return None
        return self.get_playlist(playlist_id)

    def delete_playlist(self, playlist_id: str) -> bool:
        with self._lock, self._conn:
            cur = self._conn.execute("DELETE FROM playlists WHERE id = ?", (playlist_id,))
            return cur.rowcount > 0

    def get_playlist_tracks(self, playlist_id: str) -> list[Track]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT t.*, pt.source_meta_json
                FROM playlist_tracks pt
                JOIN tracks t ON t.id = pt.track_id
                WHERE pt.playlist_id = ?
                ORDER BY pt.position ASC, pt.id ASC
                """,
                (playlist_id,),
            ).fetchall()
            tracks: list[Track] = []
            for row in rows:
                external_id = None
                raw_meta = row["source_meta_json"]
                if raw_meta:
                    try:
                        meta = json.loads(raw_meta)
                        external_id = meta.get("external_id")
                    except Exception:
                        pass
                tracks.append(
                    Track(
                        id=row["id"],
                        title=row["title"],
                        artist=row["artist"],
                        duration=row["duration"],
                        source=row["source"],
                        webpage_url=row["webpage_url"],
                        thumbnail_url=row["thumbnail_url"],
                        album=row["album"],
                        external_id=external_id,
                    )
                )
            return tracks

    def add_tracks_to_playlist(
        self,
        playlist_id: str,
        tracks: list[Track],
        source_metas: list[dict[str, Any] | None] | None = None,
    ) -> int:
        if not tracks:
            return 0
        now = time.time()
        with self._lock:
            row = self._conn.execute(
                "SELECT COALESCE(MAX(position), -1) AS max_pos FROM playlist_tracks WHERE playlist_id = ?",
                (playlist_id,),
            ).fetchone()
            pos = int(row["max_pos"]) + 1 if row else 0
            added = 0
            with self._conn:
                for idx, track in enumerate(tracks):
                    self.upsert_track(track)
                    meta = source_metas[idx] if source_metas and idx < len(source_metas) else (
                        {"external_id": track.external_id} if track.external_id else None
                    )
                    meta_json = json.dumps(meta) if meta else None
                    self._conn.execute(
                        "INSERT INTO playlist_tracks (playlist_id, track_id, position, added_at, source_meta_json) "
                        "VALUES (?, ?, ?, ?, ?)",
                        (playlist_id, track.id, pos, now, meta_json),
                    )
                    pos += 1
                    added += 1
                self._conn.execute("UPDATE playlists SET updated_at = ? WHERE id = ?", (now, playlist_id))
            return added

    def replace_playlist_tracks(self, playlist_id: str, tracks: list[Track]) -> None:
        now = time.time()
        with self._lock, self._conn:
            self._conn.execute("DELETE FROM playlist_tracks WHERE playlist_id = ?", (playlist_id,))
            for pos, track in enumerate(tracks):
                self.upsert_track(track)
                meta_json = json.dumps({"external_id": track.external_id}) if track.external_id else None
                self._conn.execute(
                    "INSERT INTO playlist_tracks (playlist_id, track_id, position, added_at, source_meta_json) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (playlist_id, track.id, pos, now, meta_json),
                )
            self._conn.execute(
                "UPDATE playlists SET updated_at = ?, last_synced_at = ? WHERE id = ?",
                (now, now, playlist_id),
            )

    def remove_playlist_track(self, playlist_id: str, position: int) -> bool:
        with self._lock, self._conn:
            rows = self._conn.execute(
                "SELECT id FROM playlist_tracks WHERE playlist_id = ? ORDER BY position ASC, id ASC",
                (playlist_id,),
            ).fetchall()
            if not (0 <= position < len(rows)):
                return False
            target_id = rows[position]["id"]
            self._conn.execute("DELETE FROM playlist_tracks WHERE id = ?", (target_id,))
            # Re-pack positions
            remaining = [r["id"] for i, r in enumerate(rows) if i != position]
            for idx, entry_id in enumerate(remaining):
                self._conn.execute("UPDATE playlist_tracks SET position = ? WHERE id = ?", (idx, entry_id))
            self._conn.execute("UPDATE playlists SET updated_at = ? WHERE id = ?", (time.time(), playlist_id))
            return True

    def reorder_playlist_track(self, playlist_id: str, from_index: int, to_index: int) -> bool:
        with self._lock, self._conn:
            rows = self._conn.execute(
                "SELECT id FROM playlist_tracks WHERE playlist_id = ? ORDER BY position ASC, id ASC",
                (playlist_id,),
            ).fetchall()
            if not (0 <= from_index < len(rows)) or not (0 <= to_index < len(rows)):
                return False
            ids = [r["id"] for r in rows]
            item = ids.pop(from_index)
            ids.insert(to_index, item)
            for idx, entry_id in enumerate(ids):
                self._conn.execute("UPDATE playlist_tracks SET position = ? WHERE id = ?", (idx, entry_id))
            self._conn.execute("UPDATE playlists SET updated_at = ? WHERE id = ?", (time.time(), playlist_id))
            return True

    # ---------------- External Source Resolution Cache ----------------

    def get_resolved_source(self, source_key: str) -> Track | None:
        if not source_key:
            return None
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM resolved_sources WHERE source_key = ?",
                (source_key,),
            ).fetchone()
            if row is None:
                return None
            return Track(
                id=row["track_id"],
                title=row["title"],
                artist=row["artist"],
                duration=row["duration"],
                source=row["source"],
                webpage_url=row["webpage_url"],
                thumbnail_url=row["thumbnail_url"],
                external_id=source_key,
            )

    def save_resolved_source(self, source_key: str, track: Track, confidence: float = 1.0) -> None:
        if not source_key or not track.webpage_url:
            return
        with self._lock, self._conn:
            self.upsert_track(track)
            self._conn.execute(
                """
                INSERT INTO resolved_sources (
                    source_key, track_id, webpage_url, source, title, artist, duration, thumbnail_url, confidence, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(source_key) DO UPDATE SET
                    track_id=excluded.track_id,
                    webpage_url=excluded.webpage_url,
                    source=excluded.source,
                    title=excluded.title,
                    artist=excluded.artist,
                    duration=excluded.duration,
                    thumbnail_url=excluded.thumbnail_url,
                    confidence=excluded.confidence,
                    updated_at=excluded.updated_at
                """,
                (
                    source_key,
                    track.id,
                    track.webpage_url,
                    track.source,
                    track.title,
                    track.artist,
                    track.duration,
                    track.thumbnail_url,
                    float(confidence),
                    time.time(),
                ),
            )

    def delete_resolved_source(self, source_key: str) -> None:
        with self._lock, self._conn:
            self._conn.execute("DELETE FROM resolved_sources WHERE source_key = ?", (source_key,))

    def all_resolved_reverse_map(self) -> dict[str, list[str]]:
        """Map resolved track_id -> list of external source_keys."""
        with self._lock:
            rows = self._conn.execute("SELECT source_key, track_id FROM resolved_sources").fetchall()
            out: dict[str, list[str]] = {}
            for row in rows:
                out.setdefault(str(row["track_id"]), []).append(str(row["source_key"]))
            return out

    # ---------------- Persistent Offline Downloads ----------------

    def record_download(self, track_key: str, file_path: str) -> None:
        if not track_key or not file_path:
            return
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT INTO downloaded_tracks (track_key, file_path, downloaded_at) VALUES (?, ?, ?) "
                "ON CONFLICT(track_key) DO UPDATE SET file_path=excluded.file_path, downloaded_at=excluded.downloaded_at",
                (track_key, str(file_path), time.time()),
            )

    def remove_download_by_path(self, file_path: str) -> None:
        if not file_path:
            return
        norm = str(Path(file_path).resolve())
        with self._lock, self._conn:
            self._conn.execute(
                "DELETE FROM downloaded_tracks WHERE file_path = ? OR file_path = ?",
                (file_path, norm),
            )

    def get_downloaded_path(self, track_key: str) -> str | None:
        if not track_key:
            return None
        with self._lock:
            row = self._conn.execute(
                "SELECT file_path FROM downloaded_tracks WHERE track_key = ?",
                (track_key,),
            ).fetchone()
            if row is None:
                return None
            fpath = str(row["file_path"])
            if Path(fpath).is_file():
                return fpath
            with self._conn:
                self._conn.execute("DELETE FROM downloaded_tracks WHERE track_key = ?", (track_key,))
            return None

    def all_downloaded_map(self) -> dict[str, str]:
        with self._lock:
            rows = self._conn.execute("SELECT track_key, file_path FROM downloaded_tracks").fetchall()
            out: dict[str, str] = {}
            stale: list[str] = []
            for row in rows:
                key = str(row["track_key"])
                fpath = str(row["file_path"])
                if Path(fpath).is_file():
                    out[key] = fpath
                else:
                    stale.append(key)
            if stale:
                with self._conn:
                    for key in stale:
                        self._conn.execute("DELETE FROM downloaded_tracks WHERE track_key = ?", (key,))
            return out

    # ---------------- Local Folders & Custom EQ Presets ----------------

    def list_local_folders(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute("SELECT * FROM local_folders ORDER BY path ASC").fetchall()
            return [
                {
                    "path": row["path"],
                    "enabled": bool(row["enabled"]),
                    "last_scanned_at": row["last_scanned_at"],
                }
                for row in rows
            ]

    def add_local_folder(self, folder_path: str) -> None:
        norm = str(Path(folder_path))
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT OR IGNORE INTO local_folders (path, enabled, last_scanned_at) VALUES (?, 1, NULL)",
                (norm,),
            )

    def remove_local_folder(self, folder_path: str) -> None:
        norm = str(Path(folder_path))
        with self._lock, self._conn:
            self._conn.execute("DELETE FROM local_folders WHERE path = ? OR path = ?", (folder_path, norm))

    def mark_folder_scanned(self, folder_path: str) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                "UPDATE local_folders SET last_scanned_at = ? WHERE path = ?",
                (time.time(), folder_path),
            )

    def load_local_tracks_cache(self) -> dict[str, dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute("SELECT * FROM local_tracks").fetchall()
            return {
                str(row["path"]): {
                    "id": row["id"],
                    "path": row["path"],
                    "title": row["title"],
                    "artist": row["artist"],
                    "album": row["album"],
                    "duration": row["duration"],
                    "mtime": float(row["mtime"] or 0.0),
                    "size": int(row["size"] or 0),
                }
                for row in rows
            }

    def get_persisted_local_tracks(self) -> list[Track]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM local_tracks ORDER BY LOWER(artist) ASC, LOWER(title) ASC"
            ).fetchall()
            out: list[Track] = []
            for row in rows:
                out.append(
                    Track(
                        id=row["id"],
                        title=row["title"],
                        artist=row["artist"],
                        duration=row["duration"],
                        source="Local",
                        webpage_url=f"local:{row['path']}",
                        album=row["album"],
                    )
                )
            return out

    def save_local_tracks_cache(self, records: list[dict[str, Any]]) -> None:
        with self._lock, self._conn:
            self._conn.execute("DELETE FROM local_tracks")
            for rec in records:
                self._conn.execute(
                    """
                    INSERT OR REPLACE INTO local_tracks (id, path, title, artist, album, duration, mtime, size)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        rec["id"],
                        rec["path"],
                        rec["title"],
                        rec["artist"],
                        rec.get("album"),
                        rec.get("duration"),
                        float(rec.get("mtime") or 0.0),
                        int(rec.get("size") or 0),
                    ),
                )

    def list_custom_eq_presets(self) -> dict[str, list[float]]:
        with self._lock:
            rows = self._conn.execute("SELECT name, gains_json FROM eq_presets ORDER BY name ASC").fetchall()
            out: dict[str, list[float]] = {}
            for row in rows:
                try:
                    gains = json.loads(row["gains_json"])
                    if isinstance(gains, list):
                        out[row["name"]] = [float(x) for x in gains[:10]]
                except Exception:
                    continue
            return out

    def save_custom_eq_preset(self, name: str, gains: list[float]) -> None:
        clean = name.strip()
        if not clean:
            return
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT INTO eq_presets (name, gains_json, updated_at) VALUES (?, ?, ?) "
                "ON CONFLICT(name) DO UPDATE SET gains_json=excluded.gains_json, updated_at=excluded.updated_at",
                (clean, json.dumps([float(g) for g in gains[:10]]), time.time()),
            )

    def delete_custom_eq_preset(self, name: str) -> bool:
        with self._lock, self._conn:
            cur = self._conn.execute("DELETE FROM eq_presets WHERE name = ?", (name,))
            return cur.rowcount > 0

    def get_library_stats(self) -> dict[str, int]:
        with self._lock:
            tracks = self._conn.execute("SELECT COUNT(*) FROM tracks").fetchone()[0]
            favorites = self._conn.execute("SELECT COUNT(*) FROM favorites").fetchone()[0]
            playlists = self._conn.execute("SELECT COUNT(*) FROM playlists").fetchone()[0]
            history = self._conn.execute("SELECT COUNT(*) FROM play_history").fetchone()[0]
            resolved = self._conn.execute("SELECT COUNT(*) FROM resolved_sources").fetchone()[0]
            return {
                "tracks": int(tracks),
                "favorites": int(favorites),
                "playlists": int(playlists),
                "history": int(history),
                "resolved_sources": int(resolved),
            }

    # ---------------- Key-Value Settings & Session ----------------

    def get_setting(self, key: str, default: str | None = None) -> str | None:
        with self._lock:
            if key in self._cached_settings:
                return self._cached_settings[key]
            row = self._conn.execute("SELECT value FROM kv WHERE key = ?", (key,)).fetchone()
            if row is None or row["value"] is None:
                return default
            val = str(row["value"])
            self._cached_settings[key] = val
            return val

    def set_setting(self, key: str, value: str) -> None:
        val_str = str(value)
        with self._lock:
            self._cached_settings[key] = val_str
            with self._conn:
                self._conn.execute(
                    "INSERT INTO kv (key, value) VALUES (?, ?) "
                    "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                    (key, val_str),
                )

    def save_session(self, queue_tracks: list[Track], current_index: int, position: float) -> None:
        """Persist active queue, current index, and track playback position."""
        payload = {
            "tracks": [t.to_dict() for t in queue_tracks],
            "current_index": current_index,
            "position": position,
        }
        self.set_setting("session_restore", json.dumps(payload))

    def load_session(self) -> dict | None:
        """Retrieve persisted session state snapshot."""
        raw = self.get_setting("session_restore")
        if not raw:
            return None
        try:
            return json.loads(raw)
        except Exception:
            return None

    def close(self) -> None:
        with self._lock:
            try:
                self._conn.close()
            except sqlite3.Error as exc:
                logger.warning("Error closing database: %s", exc)
