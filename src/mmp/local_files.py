from __future__ import annotations

import hashlib
import os
from pathlib import Path

from .downloader import probe_audio_duration
from .models import Track

SUPPORTED_LOCAL_EXTS = frozenset({".mp3", ".m4a", ".flac", ".wav", ".ogg", ".opus", ".aac", ".webm"})


def _parse_filename_metadata(path: Path) -> tuple[str, str]:
    stem = path.stem.strip()
    if " - " in stem:
        artist, title = stem.split(" - ", 1)
        return title.strip() or stem, artist.strip() or "Local File"
    parent_artist = path.parent.name.strip() if path.parent.name else "Local File"
    return stem, parent_artist


class LocalFilesService:
    """Scans user-configured folders for local audio files."""

    def scan_folders(self, folder_paths: list[str], probe_duration: bool = True) -> list[Track]:
        tracks: list[Track] = []
        seen_paths: set[str] = set()
        for raw_folder in folder_paths:
            folder = Path(raw_folder)
            if not folder.is_dir():
                continue
            for root, _dirs, files in os.walk(folder):
                for fname in files:
                    fpath = Path(root) / fname
                    if fpath.suffix.lower() not in SUPPORTED_LOCAL_EXTS:
                        continue
                    resolved = str(fpath.resolve())
                    if resolved in seen_paths:
                        continue
                    seen_paths.add(resolved)
                    title, artist = _parse_filename_metadata(fpath)
                    dur_val: int | None = None
                    if probe_duration:
                        probed = probe_audio_duration(fpath)
                        if probed is not None and probed > 0:
                            dur_val = int(round(probed))
                    tid = f"local:{hashlib.sha1(resolved.encode('utf-8')).hexdigest()[:20]}"
                    tracks.append(
                        Track(
                            id=tid,
                            title=title,
                            artist=artist,
                            duration=dur_val,
                            source="Local",
                            webpage_url=f"local:{resolved}",
                        )
                    )
        tracks.sort(key=lambda t: (t.artist.casefold(), t.title.casefold()))
        return tracks
