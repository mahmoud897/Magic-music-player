from __future__ import annotations

import hashlib
import os
import struct
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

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


def _decode_id3_text(raw: bytes) -> str:
    if not raw:
        return ""
    enc = raw[0]
    body = raw[1:]
    try:
        if enc == 0:
            text = body.decode("latin-1", errors="replace")
        elif enc == 1:
            text = body.decode("utf-16", errors="replace")
        elif enc == 2:
            text = body.decode("utf-16-be", errors="replace")
        elif enc == 3:
            text = body.decode("utf-8", errors="replace")
        else:
            text = raw.decode("utf-8", errors="replace")
    except Exception:
        return ""
    return text.replace("\x00", "").strip()


def _read_id3_tags(path: Path) -> tuple[str | None, str | None, str | None]:
    title: str | None = None
    artist: str | None = None
    album: str | None = None
    try:
        file_size = path.stat().st_size
        with open(path, "rb") as f:
            hdr = f.read(10)
            if len(hdr) == 10 and hdr[:3] == b"ID3":
                major = hdr[3]
                tag_size = (
                    ((hdr[6] & 0x7F) << 21)
                    | ((hdr[7] & 0x7F) << 14)
                    | ((hdr[8] & 0x7F) << 7)
                    | (hdr[9] & 0x7F)
                )
                data = f.read(min(tag_size, 512 * 1024))
                pos = 0
                if major in (3, 4):
                    while pos + 10 <= len(data):
                        frame_id = data[pos : pos + 4]
                        if frame_id == b"\x00\x00\x00\x00":
                            break
                        if major == 4:
                            fsize = (
                                ((data[pos + 4] & 0x7F) << 21)
                                | ((data[pos + 5] & 0x7F) << 14)
                                | ((data[pos + 6] & 0x7F) << 7)
                                | (data[pos + 7] & 0x7F)
                            )
                        else:
                            fsize = struct.unpack(">I", data[pos + 4 : pos + 8])[0]
                        if fsize <= 0 or pos + 10 + fsize > len(data):
                            break
                        payload = data[pos + 10 : pos + 10 + fsize]
                        if frame_id == b"TIT2" and not title:
                            title = _decode_id3_text(payload) or None
                        elif frame_id in (b"TPE1", b"TPE2") and not artist:
                            artist = _decode_id3_text(payload) or None
                        elif frame_id == b"TALB" and not album:
                            album = _decode_id3_text(payload) or None
                        if title and artist and album:
                            break
                        pos += 10 + fsize
            # ID3v1 fallback at EOF
            if (not title or not artist) and file_size >= 128:
                f.seek(file_size - 128)
                tail = f.read(128)
                if len(tail) == 128 and tail[:3] == b"TAG":
                    if not title:
                        title = tail[3:33].rstrip(b"\x00 ").decode("latin-1", errors="replace").strip() or None
                    if not artist:
                        artist = tail[33:63].rstrip(b"\x00 ").decode("latin-1", errors="replace").strip() or None
                    if not album:
                        album = tail[63:93].rstrip(b"\x00 ").decode("latin-1", errors="replace").strip() or None
    except Exception:
        pass
    return title, artist, album


def _read_flac_tags(path: Path) -> tuple[str | None, str | None, str | None]:
    title: str | None = None
    artist: str | None = None
    album: str | None = None
    try:
        with open(path, "rb") as f:
            if f.read(4) != b"fLaC":
                return None, None, None
            while True:
                blk = f.read(4)
                if len(blk) < 4:
                    break
                is_last = bool(blk[0] & 0x80)
                blk_type = blk[0] & 0x7F
                blk_len = int.from_bytes(blk[1:4], "big")
                if blk_type == 4 and blk_len <= 512 * 1024:  # VORBIS_COMMENT
                    data = f.read(blk_len)
                    if len(data) >= 8:
                        vendor_len = struct.unpack("<I", data[0:4])[0]
                        pos = 4 + vendor_len
                        if pos + 4 <= len(data):
                            count = struct.unpack("<I", data[pos : pos + 4])[0]
                            pos += 4
                            for _ in range(min(count, 256)):
                                if pos + 4 > len(data):
                                    break
                                clen = struct.unpack("<I", data[pos : pos + 4])[0]
                                pos += 4
                                if pos + clen > len(data):
                                    break
                                entry = data[pos : pos + clen].decode("utf-8", errors="replace")
                                pos += clen
                                if "=" in entry:
                                    k, v = entry.split("=", 1)
                                    ku = k.strip().upper()
                                    val = v.strip()
                                    if ku == "TITLE" and not title:
                                        title = val or None
                                    elif ku in ("ARTIST", "ALBUMARTIST") and not artist:
                                        artist = val or None
                                    elif ku == "ALBUM" and not album:
                                        album = val or None
                    break
                else:
                    f.seek(blk_len, os.SEEK_CUR)
                if is_last:
                    break
    except Exception:
        pass
    return title, artist, album


def _read_mp4_tags(path: Path) -> tuple[str | None, str | None, str | None]:
    title: str | None = None
    artist: str | None = None
    album: str | None = None
    try:
        file_size = path.stat().st_size
        with open(path, "rb") as f:
            def _iter_boxes(start: int, end: int):
                pos = start
                while pos + 8 <= end:
                    f.seek(pos)
                    hdr = f.read(8)
                    if len(hdr) < 8:
                        break
                    size, box = struct.unpack(">I4s", hdr)
                    hdr_len = 8
                    if size == 1:
                        ext = f.read(8)
                        if len(ext) < 8:
                            break
                        size = struct.unpack(">Q", ext)[0]
                        hdr_len = 16
                    elif size == 0:
                        size = end - pos
                    if size < hdr_len or pos + size > end + 16:
                        break
                    yield box, pos + hdr_len, min(end, pos + size)
                    pos += size

            for box, bstart, bend in _iter_boxes(0, file_size):
                if box != b"moov":
                    continue
                for cbox, cstart, cend in _iter_boxes(bstart, bend):
                    if cbox != b"udta":
                        continue
                    for mbox, mstart, mend in _iter_boxes(cstart, cend):
                        if mbox != b"meta":
                            continue
                        for ibox, istart, iend in _iter_boxes(mstart + 4, mend):
                            if ibox != b"ilst":
                                continue
                            for atom, astart, aend in _iter_boxes(istart, iend):
                                if atom not in (b"\xa9nam", b"\xa9ART", b"\xa9alb"):
                                    continue
                                for dbox, dstart, dend in _iter_boxes(astart, aend):
                                    if dbox == b"data" and dend - dstart > 8:
                                        f.seek(dstart + 8)
                                        val = f.read(min(dend - dstart - 8, 4096)).decode("utf-8", errors="replace").strip()
                                        if atom == b"\xa9nam" and not title:
                                            title = val or None
                                        elif atom == b"\xa9ART" and not artist:
                                            artist = val or None
                                        elif atom == b"\xa9alb" and not album:
                                            album = val or None
    except Exception:
        pass
    return title, artist, album


def read_audio_tags(path: Path) -> tuple[str | None, str | None, str | None]:
    """Read (title, artist, album) tags from MP3/FLAC/M4A files using lightweight pure-Python parsers."""
    ext = path.suffix.lower()
    if ext == ".mp3":
        return _read_id3_tags(path)
    if ext == ".flac":
        return _read_flac_tags(path)
    if ext in (".m4a", ".mp4", ".aac"):
        return _read_mp4_tags(path)
    return None, None, None


class LocalFilesService:
    """Scans user-configured folders for local audio files with tag parsing & incremental caching."""

    def scan_folders(
        self,
        folder_paths: list[str],
        probe_duration: bool = True,
        cached_by_path: dict[str, dict[str, Any]] | None = None,
    ) -> list[Track]:
        tracks, _ = self.scan_folders_with_cache(
            folder_paths, probe_duration=probe_duration, cached_by_path=cached_by_path
        )
        return tracks

    def scan_folders_with_cache(
        self,
        folder_paths: list[str],
        probe_duration: bool = True,
        cached_by_path: dict[str, dict[str, Any]] | None = None,
    ) -> tuple[list[Track], list[dict[str, Any]]]:
        candidates: list[tuple[Path, str, float, int]] = []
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
                    try:
                        st = fpath.stat()
                        candidates.append((fpath, resolved, float(st.st_mtime), int(st.st_size)))
                    except OSError:
                        continue

        cache_map = cached_by_path or {}

        def _process_one(item: tuple[Path, str, float, int]) -> tuple[Track, dict[str, Any]]:
            fpath, resolved, mtime, size = item
            tid = f"local:{hashlib.sha1(resolved.encode('utf-8')).hexdigest()[:20]}"
            cached = cache_map.get(resolved)
            if (
                cached is not None
                and abs(float(cached.get("mtime") or 0.0) - mtime) < 0.01
                and int(cached.get("size") or -1) == size
                and (not probe_duration or cached.get("duration") is not None)
            ):
                tr = Track(
                    id=tid,
                    title=str(cached["title"]),
                    artist=str(cached["artist"]),
                    album=cached.get("album"),
                    duration=cached.get("duration"),
                    source="Local",
                    webpage_url=f"local:{resolved}",
                )
                return tr, {
                    "id": tid,
                    "path": resolved,
                    "title": tr.title,
                    "artist": tr.artist,
                    "album": tr.album,
                    "duration": tr.duration,
                    "mtime": mtime,
                    "size": size,
                }

            tag_title, tag_artist, tag_album = read_audio_tags(fpath)
            fname_title, fname_artist = _parse_filename_metadata(fpath)
            title = tag_title or fname_title
            artist = tag_artist or fname_artist

            dur_val: int | None = None
            if probe_duration:
                probed = probe_audio_duration(fpath)
                if probed is not None and probed > 0:
                    dur_val = int(round(probed))
            elif cached is not None and cached.get("duration") is not None:
                dur_val = int(cached["duration"])

            tr = Track(
                id=tid,
                title=title,
                artist=artist,
                album=tag_album,
                duration=dur_val,
                source="Local",
                webpage_url=f"local:{resolved}",
            )
            return tr, {
                "id": tid,
                "path": resolved,
                "title": title,
                "artist": artist,
                "album": tag_album,
                "duration": dur_val,
                "mtime": mtime,
                "size": size,
            }

        results: list[tuple[Track, dict[str, Any]]] = []
        if len(candidates) <= 4:
            results = [_process_one(item) for item in candidates]
        else:
            workers = min(8, max(2, os.cpu_count() or 4))
            with ThreadPoolExecutor(max_workers=workers) as pool:
                results = list(pool.map(_process_one, candidates))

        results.sort(key=lambda pair: (pair[0].artist.casefold(), pair[0].title.casefold()))
        tracks = [pair[0] for pair in results]
        records = [pair[1] for pair in results]
        return tracks, records
